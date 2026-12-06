import { readdir, readFile, writeFile } from 'node:fs/promises';
import { extname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

function isText(value) {
  return typeof value === 'string' && value.trim().length > 0;
}

function validate(diagram) {
  if (!isText(diagram?.title) || !Array.isArray(diagram.nodes) || !diagram.nodes.length || !Array.isArray(diagram.edges)) {
    throw new Error('Provide a title, at least one node, and an edges array.');
  }
  if (!['LR', 'TB'].includes(diagram.direction)) {
    throw new Error('Set direction to LR (left to right) or TB (top to bottom).');
  }

  const nodeIds = new Set();
  for (const [index, node] of diagram.nodes.entries()) {
    if (!isText(node?.id) || !isText(node.label) || !Number.isFinite(node.x) || !Number.isFinite(node.y)) {
      throw new Error(`Node ${index + 1} needs an id, a label, and numeric x and y coordinates.`);
    }
    if (nodeIds.has(node.id)) {
      throw new Error(`Duplicate node id "${node.id}".`);
    }
    nodeIds.add(node.id);
  }

  const edgeIds = new Set();
  for (const [index, edge] of diagram.edges.entries()) {
    if (!isText(edge?.id) || !nodeIds.has(edge.source) || !nodeIds.has(edge.target)) {
      throw new Error(`Edge ${index + 1} needs an id and existing source and target node ids.`);
    }
    if (edgeIds.has(edge.id)) {
      throw new Error(`Duplicate edge id "${edge.id}".`);
    }
    if (edge.label !== undefined && !isText(edge.label)) {
      throw new Error(`Edge "${edge.id}" has an empty or invalid label.`);
    }
    edgeIds.add(edge.id);
  }
}

async function main() {
  const [input, output, ...extra] = process.argv.slice(2);
  if (!input || !output || extname(output) !== '.html' || extra.length) {
    throw new Error('Usage: node build.mjs <diagram.json> <viewer.html>');
  }

  const diagram = JSON.parse(await readFile(input, 'utf8'));
  validate(diagram);

  const viewerDir = fileURLToPath(new URL('.', import.meta.url));
  const { outputFiles, metafile } = await build({
    absWorkingDir: viewerDir,
    entryPoints: ['viewer.jsx'],
    outdir: 'dist',
    bundle: true,
    minify: true,
    jsx: 'automatic',
    legalComments: 'inline',
    metafile: true,
    write: false,
  });
  const javascript = outputFiles.find((file) => file.path.endsWith('.js')).text;
  const css = outputFiles.find((file) => file.path.endsWith('.css')).text;
  const packages = new Set();
  for (const inputPath of Object.keys(metafile.inputs)) {
    const packagePath = inputPath.match(/(?:^|\/)node_modules\/(?:@[^/]+\/)?[^/]+/);
    if (packagePath) packages.add(packagePath[0]);
  }
  const notices = await Promise.all([...packages].sort().map(async (packagePath) => {
    const folder = resolve(viewerDir, packagePath);
    const license = (await readdir(folder)).find((name) => /^LICENSE(?:\.md|\.txt)?$/i.test(name));
    if (!license) throw new Error(`Missing license for ${packagePath}.`);
    return await readFile(resolve(folder, license), 'utf8');
  }));

  // Keep JSON content from terminating its HTML script element.
  const data = JSON.stringify(diagram).replaceAll('<', '\\u003c');
  const licenses = JSON.stringify(notices).replaceAll('<', '\\u003c');
  const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Diagram viewer</title>
  <style>${css}</style>
</head>
<body>
  <div id="root"></div>
  <script type="application/json" id="diagram">${data}</script>
  <script type="application/json" id="license-notices">${licenses}</script>
  <script>${javascript}</script>
</body>
</html>
`;
  await writeFile(resolve(output), html);
  console.log(resolve(output));
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
