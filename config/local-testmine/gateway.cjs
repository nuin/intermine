const net = require('node:net');

for (const [port, host, destinationPort] of [[8096, 'app', 8096], [5432, 'database', 5432]]) {
  const server = net.createServer((client) => {
    const upstream = net.connect(destinationPort, host);
    client.on('error', () => upstream.destroy());
    upstream.on('error', () => client.destroy());
    client.on('close', () => upstream.destroy());
    upstream.on('close', () => client.destroy());
    client.pipe(upstream).pipe(client);
  });
  server.listen(port, '0.0.0.0');
}
