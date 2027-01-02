"use strict";

(() => {
  if (!window.cytoscape) return;

  const routes = [
    ["ready", "agent", "forward"],
    ["agent", "pr", "forward"],
    ["pr", "review", "forward"],
    ["review", "outcome", "forward"],
    ["outcome", "signoff", "signoff"],
    ["outcome", "human", "hold"],
    ["review", "changes", "route"],
    ["changes", "pr", "return"],
    ["agent", "pickup", "retry"],
    ["agent", "human", "hold"],
    ["review", "human", "hold"],
  ];
  const graphStyle = [
    {
      selector: "node",
      style: { shape: "round-rectangle", "background-opacity": 0 },
    },
    {
      selector: "edge",
      style: {
        width: 2, "curve-style": "straight", "line-color": "#91c7a7",
        "target-arrow-shape": "triangle", "target-arrow-color": "#91c7a7",
        "arrow-scale": 0.95,
      },
    },
    {
      selector: ".route, .return, .retry",
      style: { "line-color": "#f2bd75", "target-arrow-color": "#f2bd75" },
    },
    {
      selector: ".return",
      style: {
        "curve-style": "unbundled-bezier", "control-point-distances": -28,
        "control-point-weights": 0.55, "line-style": "dashed",
      },
    },
    {
      selector: ".retry",
      style: {
        "line-style": "dashed", "source-arrow-shape": "triangle", "source-arrow-color": "#f2bd75",
      },
    },
    {
      selector: ".hold",
      style: {
        "line-color": "#caabe9", "target-arrow-color": "#caabe9", "source-arrow-shape": "triangle",
        "source-arrow-color": "#caabe9",
      },
    },
    {
      selector: ".signoff",
      style: {
        "line-color": "#7fd4c1", "target-arrow-color": "#7fd4c1",
      },
    },
  ];

  let canvas;
  let graph;
  let sizeObserver;

  function attachGraph() {
    const layer = document.querySelector("[data-pipeline-canvas]");
    if (layer === canvas) return;
    sizeObserver?.disconnect();
    graph?.destroy();
    canvas = layer;
    if (!canvas) return;

    const topology = canvas.parentElement;
    const links = Array.from(topology.querySelectorAll("[data-stage]"));
    graph = window.cytoscape({
      container: canvas,
      elements: [
        ...links.map((link) => ({ data: { id: link.dataset.stage } })),
        ...routes.map(([source, target, classes]) => ({ data: { source, target }, classes })),
      ],
      style: graphStyle,
      layout: { name: "preset", fit: false },
      userPanningEnabled: false,
      userZoomingEnabled: false,
      autoungrabify: true,
      autounselectify: true,
    });

    function alignEdges() {
      const frame = topology.getBoundingClientRect();
      graph.resize();
      graph.batch(() => {
        for (const link of links) {
          const bounds = link.getBoundingClientRect();
          const node = graph.getElementById(link.dataset.stage);
          node.position({
            x: bounds.left - frame.left + bounds.width / 2,
            y: bounds.top - frame.top + bounds.height / 2,
          });
          node.style({ width: bounds.width + 4, height: bounds.height + 4 });
        }
      });
    }

    sizeObserver = new ResizeObserver(alignEdges);
    sizeObserver.observe(topology);
    for (const link of links) sizeObserver.observe(link);
    alignEdges();
  }

  new MutationObserver(attachGraph).observe(document.querySelector("main"), { childList: true });
  attachGraph();
})();
