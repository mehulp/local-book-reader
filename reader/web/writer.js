// Each page load of the reader is one writer, numbering everything it saves. Two saves
// can arrive out of order (a throttled save, then the flush as the window closes), and
// the server keeps the later one.

export const WRITER = crypto.randomUUID();
let sequence = 0;

// The body to send: `fields`, stamped with this writer and its next sequence number.
export function stamped(fields) {
  return JSON.stringify({ ...fields, writer: WRITER, sequence: ++sequence });
}
