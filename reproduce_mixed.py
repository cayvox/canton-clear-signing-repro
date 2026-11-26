#!/usr/bin/env python3
"""Prepare a nested transaction and capture the values needed by the review case."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

from reproduce import (
    PROTOCOL,
    SDK_VERSION,
    allocate,
    build_package,
    extract_protos,
    local_canton,
    package_id,
    prepare_exercise,
    sdk_jar,
    seed_contract,
)


def decode(prepared, workspace, jar):
    proto = extract_protos(workspace, jar)
    descriptor_file = workspace / "prepared-transaction.pb"
    subprocess.run([
        "protoc", "-I", str(proto), "--include_imports",
        f"--descriptor_set_out={descriptor_file}", str(proto / PROTOCOL),
    ], check=True)
    pool = descriptor_pool.DescriptorPool()
    for file_descriptor in descriptor_pb2.FileDescriptorSet.FromString(
        descriptor_file.read_bytes()
    ).file:
        pool.Add(file_descriptor)
    descriptor = pool.FindMessageTypeByName(
        "com.daml.ledger.api.v2.interactive.PreparedTransaction"
    )
    return message_factory.GetMessageClass(descriptor).FromString(prepared)


def node_operation(node, kind, package, entity):
    if node.WhichOneof("versioned_node") != "v1" or node.v1.WhichOneof("node_type") != kind:
        raise ValueError(f"Expected a v1 {kind} at node {node.node_id}")
    operation = getattr(node.v1, kind)
    identity = operation.template_id
    if (identity.package_id, identity.module_name, identity.entity_name) != (
        package, "MixedOperations", entity
    ):
        raise ValueError(f"Unexpected template identity at node {node.node_id}")
    return operation


def record_fields(value, fields):
    if value.WhichOneof("sum") != "record":
        raise ValueError("Expected a prepared Daml record")
    values = {field.label: field.value for field in value.record.fields}
    result = {}
    for label, value_type in fields.items():
        field = values.get(label)
        if field is None or field.WhichOneof("sum") != value_type:
            raise ValueError(f"Expected a {value_type} field named {label}")
        result[label] = getattr(field, value_type)
    return result


def observed_node(node, kind, operation, fields):
    identity = operation.template_id
    return {
        "node_id": node.node_id,
        "kind": kind,
        "template_id": {
            "package_id": identity.package_id,
            "module_name": identity.module_name,
            "entity_name": identity.entity_name,
        },
        "fields": fields,
    }


def collect_evidence(prepared, package):
    transaction = prepared.transaction
    roots = list(transaction.roots)
    if len(roots) != 1 or len(transaction.nodes) != 3:
        raise ValueError("Expected one root exercise and two nested creates")
    by_id = {node.node_id: node for node in transaction.nodes}
    root = by_id[roots[0]]
    exercise = node_operation(root, "exercise", package, "ReviewBatch")
    children = list(exercise.children)
    if (
        len(children) != 2
        or len({root.node_id, *children}) != 3
        or exercise.choice_id != "PrepareBatch"
        or exercise.consuming
    ):
        raise ValueError("Expected the nonconsuming PrepareBatch exercise and two distinct children")
    reservation_node, review_node = (by_id[node_id] for node_id in children)
    reservation = node_operation(reservation_node, "create", package, "DemoReservation")
    review = node_operation(review_node, "create", package, "ReviewRecord")
    parent = observed_node(
        root, "exercise", exercise,
        record_fields(exercise.chosen_value, {"batchReference": "text"}),
    )
    parent.update(choice_id=exercise.choice_id, consuming=exercise.consuming, children=children)
    return {
        "canton_version": SDK_VERSION,
        "roots": roots,
        "nodes": [
            parent,
            observed_node(
                reservation_node, "create", reservation,
                record_fields(reservation.argument, {"asset": "text", "amount": "numeric"}),
            ),
            observed_node(
                review_node, "create", review,
                record_fields(review.argument, {"reference": "text"}),
            ),
        ],
    }


def run(workspace, jar):
    project = "mixed-operations"
    dar = build_package(workspace, project, "clear-signing-mixed-operations-1.0.0.dar")
    package = package_id(dar)
    template = f"{package}:MixedOperations:ReviewBatch"
    with local_canton(workspace, project, dar) as port:
        party = allocate(port, "fixture-batch-owner")
        contract, synchronizer = seed_contract(port, party, template, {"owner": party})
        prepared = prepare_exercise(port, party, synchronizer, {
            "templateId": template,
            "contractId": contract,
            "choice": "PrepareBatch",
            "choiceArgument": {"batchReference": "batch-review"},
        })
    return collect_evidence(decode(prepared, workspace, jar), package), prepared


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared-out", type=Path, help="also write the raw PreparedTransaction protobuf")
    args = parser.parse_args()
    jar = sdk_jar()
    with tempfile.TemporaryDirectory(prefix="canton-clear-signing-mixed-") as directory:
        observed, prepared = run(Path(directory), jar)
    if args.prepared_out:
        args.prepared_out.write_bytes(prepared)
    print(json.dumps(observed, indent=2))
