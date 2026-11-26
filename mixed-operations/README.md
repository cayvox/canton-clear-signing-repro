# Mixed descriptor coverage in one prepared transaction

This test case illustrates the [Clear Signing draft's behavior when a descriptor
cannot be matched](https://github.com/canton-foundation/cips/blob/bf2e573d6de1c1d601edb6d73928304dd132dcd3/cip-tbd/cip-tbd.md#L355-L366).
One prepared Canton transaction contains an exercise with two child creates.

| Node | Prepared operation | Expected signing view |
| --- | --- | --- |
| `0` | `ReviewBatch.PrepareBatch` | Explain the batch. |
| `1` | Create `DemoReservation` | Explain the reservation record and show its asset `DEMO` and exact amount `25.125`. |
| `2` | Create `ReviewRecord` | Keep the operation visible and indicate that its interpretation is unavailable. |

The Daml contracts are synthetic records for a local sandbox. The script
submits one seed contract, then prepares the batch exercise for inspection.

## Use the test case in a wallet

1. Use [observed.json](observed.json) for the relevant decoded transaction
   fields or generate the original `PreparedTransaction` protobuf below.
2. Configure descriptors for `ReviewBatch` and `DemoReservation`, using the
   exact template identities and the root choice from the transaction.
   [case.json](case.json) describes the coverage and expected operations in this
   fixture. Its node IDs identify nodes in this test input. Use your
   wallet's descriptor format and match by template identity and operation.
3. Compare your signing view or its internal operation model with the expected
   results. The amount comes from the first child and should preserve the exact
   decimal value. The second child stays visible as uninterpreted even though
   the batch and first child can be explained. Wallets can choose how to label
   and group the operations.

## Reproduce from a clean checkout

From the repository root, with the [Canton tool prerequisites](../README.md#reproduce)
and Python 3.9 or newer:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r mixed-operations/requirements.txt
.venv/bin/python reproduce_mixed.py --prepared-out prepared-mixed.pb > observed-mixed.json
diff -u mixed-operations/observed.json observed-mixed.json
```

An empty diff confirms the decoded nodes, hierarchy and values match the
checked-in snapshot. The raw protobuf contains per-run sandbox metadata and
identifiers. The JSON snapshot keeps the stable fields relevant to this case.
