import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Background,
  MarkerType,
  MiniMap,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useNodesInitialized,
  useReactFlow,
  useViewport,
} from '@xyflow/react';
import { toPng } from 'html-to-image';
import '@xyflow/react/dist/style.css';
import './viewer.css';

const diagram = JSON.parse(document.getElementById('diagram').textContent);
const horizontal = diagram.direction === 'LR';
const minZoom = 0.05;
const maxZoom = 4;
const fitOptions = { padding: '12%', maxZoom: 1.2 };
const nodes = diagram.nodes.map(({ id, label, x, y }) => ({
  id,
  data: { label },
  position: { x, y },
  sourcePosition: horizontal ? Position.Right : Position.Bottom,
  targetPosition: horizontal ? Position.Left : Position.Top,
}));
const edges = diagram.edges.map(({ id, source, target, label }) => ({
  id,
  source,
  target,
  label,
  selectable: false,
  markerEnd: { type: MarkerType.ArrowClosed, color: '#7950d5' },
}));

function download(href, extension) {
  const filename = decodeURIComponent(location.pathname.split('/').pop()).replace(/\.html$/, '');
  const link = document.createElement('a');
  link.href = href;
  link.download = `${filename || 'diagram'}.${extension}`;
  document.body.append(link);
  link.click();
  link.remove();
}

function ZoomControls() {
  const { fitView, getZoom, zoomTo } = useReactFlow();
  const { zoom } = useViewport();
  const step = 1.35;

  return (
    <Panel position="bottom-left" className="zoom-controls" role="group" aria-label="Viewport controls">
      <button type="button" aria-label="Zoom Out" disabled={zoom <= minZoom} onClick={() => zoomTo(getZoom() / step)}>−</button>
      <span aria-label="Zoom level">{Math.round(zoom * 100)}%</span>
      <button type="button" aria-label="Zoom In" disabled={zoom >= maxZoom} onClick={() => zoomTo(getZoom() * step)}>+</button>
      <button type="button" aria-label="Fit View" onClick={() => fitView(fitOptions)}>Fit</button>
    </Panel>
  );
}

function DiagramViewer() {
  const frame = useRef(null);
  const { getNodesBounds, getNodes, getViewport, setViewport } = useReactFlow();
  const ready = useNodesInitialized();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');

  useEffect(() => {
    const canvas = frame.current;

    function zoomOnWheel(event) {
      // React Flow still handles pinch and modified scrolling.
      if (event.ctrlKey || event.metaKey || !event.deltaY || event.target.closest('.react-flow__panel')) {
        return;
      }
      event.preventDefault();

      const { left, top, height } = canvas.getBoundingClientRect();
      let delta = event.deltaY;
      if (event.deltaMode === WheelEvent.DOM_DELTA_LINE) delta *= 24;
      if (event.deltaMode === WheelEvent.DOM_DELTA_PAGE) delta *= height;
      delta = Math.max(-180, Math.min(180, delta));

      const current = getViewport();
      const zoom = Math.max(minZoom, Math.min(maxZoom, current.zoom * 2 ** (-delta * 0.004)));
      if (zoom === current.zoom) return;

      const ratio = zoom / current.zoom;
      const x = event.clientX - left;
      const y = event.clientY - top;
      setViewport({ x: x - (x - current.x) * ratio, y: y - (y - current.y) * ratio, zoom });
    }

    canvas.addEventListener('wheel', zoomOnWheel, { passive: false });
    return () => canvas.removeEventListener('wheel', zoomOnWheel);
  }, [getViewport, setViewport]);

  async function downloadPng() {
    setExportError('');
    setExporting(true);
    try {
      const viewport = frame.current.querySelector('.react-flow__viewport');
      const bounds = getNodesBounds(getNodes());
      const padding = 48;
      const width = Math.ceil(bounds.width) + 2 * padding;
      const height = Math.ceil(bounds.height) + 2 * padding;
      const image = await toPng(viewport, {
        width,
        height,
        pixelRatio: 2,
        backgroundColor: '#ffffff',
        style: {
          transform: `translate(${padding - bounds.x}px, ${padding - bounds.y}px)`,
        },
      });
      if (!image.startsWith('data:image/png')) {
        throw new Error('The browser could not render the diagram.');
      }

      download(image, 'png');
    } catch {
      setExportError('PNG export failed. Try opening this file in Chrome.');
    } finally {
      setExporting(false);
    }
  }

  function downloadLayout() {
    const positions = new Map(getNodes().map(({ id, position }) => [id, position]));
    const updated = {
      ...diagram,
      nodes: diagram.nodes.map((node) => ({ ...node, ...positions.get(node.id) })),
    };
    const blob = new Blob([JSON.stringify(updated, null, 2) + '\n'], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    download(url, 'json');
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <main>
      <header>
        <h1 id="diagram-title">{diagram.title}</h1>
        <div className="downloads">
          <button type="button" onClick={downloadLayout} disabled={!ready}>Download JSON</button>
          <button type="button" onClick={downloadPng} disabled={!ready || exporting}>
            {exporting ? 'Exporting…' : 'Download PNG'}
          </button>
        </div>
      </header>
      {exportError && <p role="alert">{exportError}</p>}
      <section className="canvas" ref={frame} aria-labelledby="diagram-title">
        <ReactFlow
          defaultNodes={nodes}
          defaultEdges={edges}
          nodesDraggable
          nodesConnectable={false}
          edgesFocusable={false}
          deleteKeyCode={null}
          selectionKeyCode={null}
          multiSelectionKeyCode={null}
          fitView
          minZoom={minZoom}
          maxZoom={maxZoom}
          zoomOnScroll={false}
          fitViewOptions={fitOptions}
        >
          <Background gap={20} size={1} color="#cbc7d3" />
          <MiniMap
            pannable
            zoomable
            style={{ width: 144, height: 98 }}
            nodeColor="#c6b6f1"
            maskColor="rgb(69 39 130 / 10%)"
          />
          <ZoomControls />
        </ReactFlow>
      </section>
    </main>
  );
}

document.title = diagram.title;
createRoot(document.getElementById('root')).render(
  <ReactFlowProvider>
    <DiagramViewer />
  </ReactFlowProvider>,
);
