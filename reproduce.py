#!/usr/bin/env python3
"""Prepare a local exercise and verify its template and interface package IDs."""

import base64
import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

SDK_VERSION = "3.4.11"
ROOT = Path(__file__).resolve().parent
PROTOCOL = "com/daml/ledger/api/v2/interactive/interactive_submission_service.proto"


def package_id(dar):
    with ZipFile(dar) as archive:
        manifest = archive.read("META-INF/MANIFEST.MF").decode()
    manifest = manifest.replace("\r\n", "\n").replace("\n ", "")
    match = re.search(r"^Main-Dalf: .*?-([a-f0-9]{64})\.dalf$", manifest, re.M)
    if not match:
        raise ValueError(f"No main package ID found in {dar.name}")
    return match[1]


def unused_ports(count):
    sockets = []
    try:
        for _ in range(count):
            sock = socket.socket()
            sockets.append(sock)
            sock.bind(("127.0.0.1", 0))
        return [str(sock.getsockname()[1]) for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


def request(port, path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        raise RuntimeError(f"{path}: HTTP {error.code}: {detail}") from error


def allocate(port, label):
    return request(port, "/v2/parties", {"partyIdHint": label})["partyDetails"]["party"]


def seed_contract(port, party, template_id, fields):
    transaction = request(port, "/v2/commands/submit-and-wait-for-transaction", {
        "commands": {
            "userId": "clear-signing-fixture",
            "commandId": uuid.uuid4().hex,
            "actAs": [party],
            "commands": [{"CreateCommand": {
                "templateId": template_id,
                "createArguments": fields,
            }}],
        },
        "transactionFormat": {
            "eventFormat": {"filtersByParty": {party: {"cumulative": []}}, "verbose": True},
            "transactionShape": "TRANSACTION_SHAPE_ACS_DELTA",
        },
    })["transaction"]
    contract = next(event["CreatedEvent"]["contractId"] for event in transaction["events"]
                    if "CreatedEvent" in event)
    return contract, transaction["synchronizerId"]


def prepare_exercise(port, party, synchronizer, exercise_command):
    result = request(port, "/v2/interactive-submission/prepare", {
        "userId": "clear-signing-fixture",
        "commandId": uuid.uuid4().hex,
        "actAs": [party],
        "synchronizerId": synchronizer,
        "packageIdSelectionPreference": [],
        "prefetchContractKeys": [],
        "verboseHashing": False,
        "commands": [{"ExerciseCommand": exercise_command}],
    })
    return base64.b64decode(result["preparedTransaction"], validate=True)


def prepare(port, template, interface):
    sender = allocate(port, "fixture-sender")
    recipient = allocate(port, "fixture-recipient")
    contract, synchronizer = seed_contract(
        port, sender, template + ":TransferApp:ExampleOffer", {"sender": sender},
    )
    return prepare_exercise(port, sender, synchronizer, {
        "templateId": interface + ":TransferApi:ReviewableTransfer",
        "contractId": contract,
        "choice": "PreviewTransfer",
        "choiceArgument": {"recipient": recipient, "amount": "25.125"},
    })


def extract_protos(workspace, jar):
    proto = workspace / "proto"
    with ZipFile(jar) as archive:
        for name in archive.namelist():
            if name.endswith(".proto") and name.startswith(("com/daml/", "google/", "scalapb/")):
                path = proto / name
                if proto.resolve() not in path.resolve().parents:
                    raise ValueError("Unexpected proto file path in SDK archive")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(name))
    return proto


def decode(prepared, workspace, jar):
    proto = extract_protos(workspace, jar)
    result = subprocess.run([
        "protoc", "-I", str(proto),
        "--decode=com.daml.ledger.api.v2.interactive.PreparedTransaction", str(proto / PROTOCOL),
    ], input=prepared, stdout=subprocess.PIPE, check=True)
    return result.stdout.decode()


def collect_evidence(text, template, interface):
    start = re.findall(r"(?m)^[ \t]+exercise \{\n", text)
    if len(start) != 1:
        raise ValueError("Expected precisely one exercise in the prepared transaction")

    def identifier(name):
        match = re.search(fr"(?m)^\s*{name} \{{([^{{}}]+)\}}", text)
        if not match:
            raise ValueError(f"Prepared exercise is missing {name}")
        return dict(re.findall(r'(package_id|module_name|entity_name): "([^"]+)"', match[1]))

    observed = {
        "canton_version": SDK_VERSION,
        "template_id": identifier("template_id"),
        "interface_id": identifier("interface_id"),
        "choice_id": re.search(r'choice_id: "([^"]+)"', text)[1],
        "amount": re.search(r'numeric: "([^"]+)"', text)[1],
    }
    if observed["template_id"] != {
        "package_id": template, "module_name": "TransferApp", "entity_name": "ExampleOffer"
    } or observed["interface_id"] != {
        "package_id": interface, "module_name": "TransferApi", "entity_name": "ReviewableTransfer"
    } or template == interface:
        raise ValueError("Exercise did not retain the two expected, distinct package IDs")
    if observed["choice_id"] != "PreviewTransfer" or observed["amount"] != "25.1250000000":
        raise ValueError("Exercise did not retain the expected choice or exact amount")
    return observed


def build_package(workspace, name, archive_name):
    destination = workspace / name
    destination.mkdir()
    shutil.copyfile(ROOT / name / "daml.yaml", destination / "daml.yaml")
    shutil.copytree(ROOT / name / "daml", destination / "daml")
    subprocess.run(["daml", "build"], cwd=destination, stdout=sys.stderr, check=True)
    return destination / ".daml" / "dist" / archive_name


@contextmanager
def local_canton(workspace, project, dar):
    flags = ("port", "json-api-port", "admin-api-port", "sequencer-public-port",
             "sequencer-admin-port", "mediator-admin-port")
    ports = unused_ports(len(flags))
    ready = workspace / "ledger.port"
    json_port = workspace / "json.port"
    log = workspace / "sandbox.log"
    command = ["daml", "sandbox", "--shutdown-stdin-close"]
    for flag, port in zip(flags, ports):
        command.extend([f"--{flag}", port])
    command.extend(["--port-file", str(ready), "--json-api-port-file", str(json_port),
                    "--dar", str(dar)])
    with log.open("w") as output:
        sandbox = subprocess.Popen(command, cwd=workspace / project,
                                   stdin=subprocess.PIPE, stdout=output, stderr=output)
    try:
        deadline = time.monotonic() + 90
        while not ready.exists() or not json_port.exists():
            if sandbox.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"Sandbox did not start:\n{log.read_text()[-3500:]}")
            time.sleep(0.2)
        port = int(json_port.read_text().strip())
        if port != int(ports[1]) or request(port, "/v2/version")["version"] != SDK_VERSION:
            raise RuntimeError("Sandbox port or version did not match the fixture")
        yield port
    finally:
        sandbox.stdin.close()
        try:
            sandbox.wait(timeout=15)
        except subprocess.TimeoutExpired:
            sandbox.terminate()
            sandbox.wait(timeout=5)


def run(workspace, jar):
    interface_dar = build_package(workspace, "interface", "clear-signing-example-api-1.0.0.dar")
    template_dar = build_package(workspace, "template", "clear-signing-example-app-1.0.0.dar")
    template, interface = package_id(template_dar), package_id(interface_dar)
    with local_canton(workspace, "template", template_dar) as port:
        prepared = prepare(port, template, interface)
    return collect_evidence(decode(prepared, workspace, jar), template, interface)


def sdk_jar():
    for binary in ("daml", "protoc"):
        if shutil.which(binary) is None:
            sys.exit(f"Required executable is missing: {binary}")
    jar = Path.home() / f".daml/sdk/{SDK_VERSION}/canton/canton.jar"
    if not jar.is_file():
        sys.exit(f"Install Daml SDK {SDK_VERSION} in the standard Daml SDK directory.")
    return jar


if __name__ == "__main__":
    jar = sdk_jar()
    with tempfile.TemporaryDirectory(prefix="canton-clear-signing-") as directory:
        print(json.dumps(run(Path(directory), jar), indent=2))
