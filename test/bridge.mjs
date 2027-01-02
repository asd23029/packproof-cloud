// Opens blood/bridge, built as WebAssembly, for the tests.
import { readFileSync } from 'node:fs';

export async function openBridge(path = new URL('../blood/target/bridge.wasm', import.meta.url)) {
  const { instance: { exports: x } } = await WebAssembly.instantiate(readFileSync(path), {});
  x.__wasm_call_ctors?.();
  const desk = x.bridge_open(), put = (bytes) => { const at = x.blood_alloc(bytes.length || 1, 16) >>> 0; new Uint8Array(x.memory.buffer, at, bytes.length).set(bytes); return at; };
  const utf8 = new TextEncoder(), raw = (op, input) => {
    const name = utf8.encode(op), a = put(name), b = put(input), n = x.bridge_call(desk, a, name.length, b, input.length) >>> 0, out = x.blood_alloc(n || 1, 16) >>> 0;
    x.bridge_read(desk, out, n);
    const copy = new Uint8Array(x.memory.buffer, out, n).slice();
    x.blood_free(a, name.length); x.blood_free(b, input.length || 1); x.blood_free(out, n || 1);
    return copy;
  };
  const call = (op, input = null) => JSON.parse(new TextDecoder().decode(raw(op, input instanceof Uint8Array ? input : utf8.encode(JSON.stringify(input)))));
  call.raw = raw;
  return call;
}
