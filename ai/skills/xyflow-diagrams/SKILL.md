---
name: xyflow-diagrams
description: Create, update, or view interactive architecture diagrams, dependency graphs, and flowcharts with XYFlow (React Flow). Use when the user asks for XYFlow, an interactive diagram, or a Mermaid conversion with a Markdown preview.
---

# XYFlow diagrams

Keep one `<name>.json` source file per diagram. Generate a standalone HTML viewer with pan, zoom, fit, and a minimap. Export a PNG from the viewer when the diagram belongs in Markdown.

Choose XYFlow when readers benefit from exploring the graph or the layout needs explicit placement. Mermaid keeps a small static diagram editable directly in Markdown when the target reader supports it. Honor an explicit format choice.

## Create or update a diagram

1. Start with [the example graph](references/example.json). Each node has a unique `id`, a plain-text `label`, and numeric `x` and `y` positions. Each edge has a unique `id`, a `source` and `target` pointing at known node IDs, and an optional plain-text `label`. Set `direction` to `LR` for left-to-right ports or `TB` for top-to-bottom ports. Coordinates control the layout. Use roughly 280 px between columns for the 180 px node cards and allow space for wrapped labels and branches.
2. Build the HTML with the commands below. Open the HTML in a browser to check node placement, arrow direction, and label readability. Scroll to zoom around the pointer, drag the canvas to pan, and use **Fit** to restore the overview. For a conversion, preserve the original relationships and branch labels.
3. For Markdown, use **Download PNG** and put the image beside the document or in the repo's existing docs assets directory. The export frames the whole diagram independently of the current zoom. Refresh the PNG and HTML after changes to the JSON.

Drag nodes in the browser to refine the layout. From the keyboard, focus a node, press Enter to select it, then use the arrow keys to move it. **Download JSON** saves the new positions. Use that file as the diagram source for future builds. **Download PNG** captures the current arrangement.

## Build and view

Use Node.js 18 or newer and npm. Run these commands from the skill directory or substitute its absolute path. Pass absolute paths to your source and output. Install dependencies in scratch space so skill syncing only copies source files.

```bash
viewer_dir=$(mktemp -d)
cp scripts/viewer/{package.json,package-lock.json,build.mjs,viewer.jsx,viewer.css} "$viewer_dir/"
(cd "$viewer_dir" && npm ci --ignore-scripts)
node "$viewer_dir/build.mjs" /path/to/diagram.json /path/to/diagram.html
```

For a first run, pass the absolute path to `references/example.json` as the source. The build needs registry access on the first install. The generated HTML opens directly in a browser and works offline.

Use a relative image path in Markdown. Link to the HTML when readers can open the artifact locally or on a static host. GitHub displays checked-in HTML as source, so describe that link as a download when sharing it from a repository.

```markdown
![Review leads to publication when approved or revision when changes are requested.](./publishing.png)

[Open interactive diagram](./publishing.html)
```

For the viewer API or to add layout beyond explicit coordinates, see the [React Flow reference](https://reactflow.dev/api-reference/react-flow) and [layout guide](https://reactflow.dev/learn/layouting/layouting).
