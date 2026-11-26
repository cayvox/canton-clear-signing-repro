# Canton Clear Signing examples

These small Canton fixtures support discussion and shared testing for the
[Clear Signing draft](https://github.com/canton-foundation/cips/pull/299).

- [Cross-package interface identity](#cross-package-interface-identity)
- [Mixed descriptor coverage in one prepared transaction](mixed-operations/)
- [Contract reference resolved from prepared input metadata](contract-reference/)

## Cross-package interface identity

This standalone reproduction accompanies the interface-qualification question in
[Clear Signing draft PR #299](https://github.com/canton-foundation/cips/pull/299).
On Canton 3.4.11, a single prepared exercise contains two distinct package IDs:

| Prepared exercise field | Entity | Package ID prefix |
| --- | --- | --- |
| `template_id` | `TransferApp:ExampleOffer` | `181e35ce` |
| `interface_id` | `TransferApi:ReviewableTransfer` | `9686249d` |

[Observed output](observed-example.json) contains both full IDs.

The Daml interface `TransferApi:ReviewableTransfer` lives in
`clear-signing-example-api`. The implementation template `TransferApp:ExampleOffer`
lives in `clear-signing-example-app`, which imports the compiled interface package.
The interface choice `PreviewTransfer` accepts a party and a decimal amount.
It has no transfer or settlement effect.

## Reproduce

Install Daml SDK 3.4.11 in the standard Daml Assistant directory, a JDK supported
by that SDK, Python 3 and the Protobuf compiler (`protoc`). Then run:

```sh
python3 reproduce.py > observed.json
diff -u observed-example.json observed.json
```

The script builds both packages, starts a new local Canton sandbox and creates
one example contract for a local fixture party. Then it prepares an exercise
through the interface, decodes Canton’s serialized response with the proto from
the installed SDK, and checks the package IDs, choice and exact decimal amount.
It signs and executes no prepared exercise. The sandbox and build files are
temporary. The JSON contains only the fields relevant to this reproduction.

## What the test establishes

Canton reports the template identity from the application package and the
interface identity from the API package. The identifiers differ even though they
describe the same exercise. The example provides an input for the future
descriptor-matching test. It does not choose a descriptor representation or test
wallet fallback before the CIP authors settle that behavior.

Once the rule is clear, the next fixture can pair these observed identities with
a descriptor and the expected match. A second case can cover a missing interface
identifier and the expected fallback.
