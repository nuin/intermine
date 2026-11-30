const net = require('node:net');

function createGateway(host, destinationPort) {
  return net.createServer({ allowHalfOpen: true }, (client) => {
    const upstream = net.connect({ port: destinationPort, host, allowHalfOpen: true });
    client.on('error', () => upstream.destroy());
    upstream.on('error', () => client.destroy());
    client.on('close', () => {
      if (!client.readableEnded || !client.writableFinished) upstream.destroy();
    });
    upstream.on('close', () => {
      if (!upstream.readableEnded || !upstream.writableFinished) client.destroy();
    });
    client.pipe(upstream).pipe(client);
  });
}

if (require.main === module) {
  for (const [port, host, destinationPort] of [[8096, 'app', 8096], [5432, 'database', 5432]]) {
    createGateway(host, destinationPort).listen(port, '0.0.0.0');
  }
}

module.exports = { createGateway };
