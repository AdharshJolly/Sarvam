import { expect, test } from "bun:test";
import { frameReader } from "./sse";

test("frames cut anywhere arrive whole, once and in order", () => {
  const text = 'id: 1\ndata: {"id":1}\n\n: keepalive\n\nid: 2\ndata: {"id":2}\n\nid: 3\ndata: {"id"';
  for (let size = 1; size <= text.length; size += 1) {
    const got: string[] = [];
    const read = frameReader((d) => got.push(d));
    for (let i = 0; i < text.length; i += size) read(text.slice(i, i + size));
    expect(got).toEqual(['{"id":1}', '{"id":2}']);
  }
});
