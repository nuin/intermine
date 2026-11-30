const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { once } = require('node:events');
const net = require('node:net');
const { test } = require('node:test');
const { createGateway } = require('./gateway.cjs');

test('a half-closed request receives the complete large response with backpressure', async () => {
  const payload = Buffer.alloc(16 * 1024 * 1024, 'biological-export');
  const backend = net.createServer({ allowHalfOpen: true }, (socket) => {
    socket.on('error', () => socket.destroy());
    socket.on('end', () => socket.end(payload));
    socket.resume();
  });
  backend.listen(0, '127.0.0.1');
  await once(backend, 'listening');
  const gateway = createGateway('127.0.0.1', backend.address().port);
  gateway.listen(0, '127.0.0.1');
  await once(gateway, 'listening');
  const client = net.connect(gateway.address().port, '127.0.0.1');
  const hash = createHash('sha256');
  let bytes = 0;
  client.on('data', (chunk) => {
    bytes += chunk.length;
    hash.update(chunk);
    client.pause();
    setTimeout(() => client.resume(), 1);
  });
  try {
    client.end('GET EXPORT\n');
    await Promise.race([
      once(client, 'end'),
      new Promise((_, reject) => setTimeout(() => reject(new Error('Export timed out')), 10000).unref()),
    ]);
    assert.equal(bytes, payload.length);
    assert.equal(hash.digest('hex'), createHash('sha256').update(payload).digest('hex'));
  } finally {
    client.destroy();
    gateway.close();
    backend.close();
  }
});
