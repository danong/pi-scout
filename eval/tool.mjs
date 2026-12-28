// Runs entirely inside bubblewrap. Use Pi's actual implementations and schemas.
import * as pi from '@earendil-works/pi-coding-agent';
import { readFileSync } from 'node:fs';

const tool = pi[process.argv[2]]('/work');
try {
  const result = await tool.execute('call', JSON.parse(readFileSync(0, 'utf8')));
  console.log(JSON.stringify({ result }));
} catch (e) {
  console.log(JSON.stringify({ error: e.message }));
}
