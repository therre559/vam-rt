// Preload for every Voxta-script test:  node --import ./voxta/test/register.mjs --test "voxta/test/*.test.mjs"
// Voxta runs scripts as ES modules with a host-provided "@voxta" module and EXTENSIONLESS relative imports (`import './mood'`).
// Neither resolves under plain node, so one resolve hook maps both:
//   '@voxta'            -> voxta/test/host.mjs (the chat stub)
//   './name' (no ext)   -> './name.mjs' when that file exists (the scripts extracted from the scenario JSON are written as .mjs)
// Shape taken from 01-RESEARCH.md Code Example 1, which was run on this machine (Node 24, module.registerHooks).
// The host path comes from import.meta.url, not process.cwd(), so it works from any directory.
import { registerHooks } from 'node:module';
import { pathToFileURL, fileURLToPath } from 'node:url';
import path from 'node:path';
import fs from 'node:fs';

const hostUrl = new URL('./host.mjs', import.meta.url).href;

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === '@voxta') return { url: hostUrl, shortCircuit: true };
    if (specifier.startsWith('./') && !path.extname(specifier) && context.parentURL && context.parentURL.startsWith('file:')) {
      const p = path.resolve(path.dirname(fileURLToPath(context.parentURL)), specifier + '.mjs');
      if (fs.existsSync(p)) return { url: pathToFileURL(p).href, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
});
