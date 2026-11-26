# Contract reference resolved from prepared input metadata

This example illustrates the [Clear Signing draft's contract reference
lookup](https://github.com/canton-foundation/cips/blob/bf2e573d6de1c1d601edb6d73928304dd132dcd3/cip-tbd/cip-tbd.md#L228-L240).
The script creates two synthetic contracts in a local sandbox and prepares
one choice exercise on `ReferenceReview`. The choice takes a separate
`ReviewContext` contract ID in its `reference` argument.

The [observed Canton 3.4.11 output](observed.json) captures the following:

- The choice argument identifies a contract distinct from the exercise target.
- The matching operation in the transaction tree is a `Fetch`.
- The prepared transaction's `metadata.input_contracts` contains a matching
  creation record with the exact template identity and the original
  `purpose` value, `demo-settlement`.

A wallet can read these details from the prepared payload before considering
an authorized ledger lookup. The draft's descriptor verification and trust
checks still apply. The fixture compares the raw contract IDs before
producing a small snapshot of the stable fields.

## Reproduce from a clean checkout

From the repository root, with the [Canton tool prerequisites](../README.md#reproduce)
and Python 3.9 or newer:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python reproduce_contract_reference.py --prepared-out prepared-reference.pb > observed-reference.json
diff -u contract-reference/observed.json observed-reference.json
```

The script submits the two seed contracts to its temporary sandbox. The
`CheckReference` exercise is prepared for inspection. The raw protobuf
contains per-run sandbox identifiers and metadata.
