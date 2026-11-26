"""Decode a PreparedTransaction using the Protobuf definitions bundled with Canton."""

import subprocess

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

from reproduce import PROTOCOL, extract_protos


def decode_prepared(prepared, workspace, jar):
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
