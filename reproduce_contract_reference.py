#!/usr/bin/env python3
"""Prove where Canton includes the create data for a referenced input contract."""

import argparse
import json
import tempfile
from pathlib import Path

from prepared_transaction import decode_prepared, record_fields
from reproduce import (
    SDK_VERSION,
    allocate,
    build_package,
    local_canton,
    package_id,
    prepare_exercise,
    sdk_jar,
    seed_contract,
)


def collect_evidence(prepared, package):
    transaction = prepared.transaction
    nodes = {node.node_id: node.v1 for node in transaction.nodes}
    roots = list(transaction.roots)
    if len(roots) != 1 or len(nodes) != 2 or nodes[roots[0]].WhichOneof("node_type") != "exercise":
        raise ValueError("Expected a tree with one root exercise and one child")
    exercise = nodes[roots[0]].exercise
    if exercise.choice_id != "CheckReference":
        raise ValueError("Expected the CheckReference choice")
    reference = record_fields(exercise.chosen_value, {"reference": "contract_id"})["reference"]
    if not reference or reference == exercise.contract_id:
        raise ValueError("Expected a reference to a separate contract in the choice argument")

    if len(exercise.children) != 1:
        raise ValueError("Expected the exercise to have one child")
    child = nodes[exercise.children[0]]
    child_kind = child.WhichOneof("node_type")
    if child_kind != "fetch" or child.fetch.contract_id != reference:
        raise ValueError("Expected a Fetch matching the choice argument")

    matching_inputs = [
        entry.v1 for entry in prepared.metadata.input_contracts
        if entry.WhichOneof("contract") == "v1" and entry.v1.contract_id == reference
    ]
    if len(matching_inputs) != 1:
        raise ValueError("Expected exactly one input contract matching the argument")
    contract = matching_inputs[0]
    identity = contract.template_id
    if (identity.package_id, identity.module_name, identity.entity_name) != (
        package, "ContractReference", "ReviewContext"
    ):
        raise ValueError("The referenced input contract did not have the expected template")
    fields = record_fields(contract.argument, {"purpose": "text"})
    if fields["purpose"] != "demo-settlement":
        raise ValueError("The input contract did not retain its original create argument")
    return {
        "canton_version": SDK_VERSION,
        "exercise": {
            "choice_id": exercise.choice_id,
            "contract_id_argument": "reference",
            "referenced_contract_is_exercise_target": reference == exercise.contract_id,
        },
        "referenced_contract": {
            "matching_tree_nodes": [child_kind],
            "input_contract_metadata_matches": len(matching_inputs),
            "template_id": {
                "package_id": identity.package_id,
                "module_name": identity.module_name,
                "entity_name": identity.entity_name,
            },
            "create_arguments": fields,
        },
    }


def run(workspace, jar):
    project = "contract-reference"
    dar = build_package(workspace, project, "clear-signing-contract-reference-1.0.0.dar")
    package = package_id(dar)
    review_template = f"{package}:ContractReference:ReferenceReview"
    context_template = f"{package}:ContractReference:ReviewContext"
    with local_canton(workspace, project, dar) as port:
        owner = allocate(port, "fixture-reference-owner")
        review, synchronizer = seed_contract(port, owner, review_template, {"owner": owner})
        context, context_synchronizer = seed_contract(
            port, owner, context_template, {"owner": owner, "purpose": "demo-settlement"},
        )
        if context_synchronizer != synchronizer:
            raise ValueError("Expected both fixture contracts on the same synchronizer")
        prepared = prepare_exercise(port, owner, synchronizer, {
            "templateId": review_template,
            "contractId": review,
            "choice": "CheckReference",
            "choiceArgument": {"reference": context},
        })
    return collect_evidence(decode_prepared(prepared, workspace, jar), package), prepared


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared-out", type=Path, help="also write the raw PreparedTransaction protobuf")
    args = parser.parse_args()
    jar = sdk_jar()
    with tempfile.TemporaryDirectory(prefix="canton-clear-signing-reference-") as directory:
        observed, prepared = run(Path(directory), jar)
    if args.prepared_out:
        args.prepared_out.write_bytes(prepared)
    print(json.dumps(observed, indent=2))
