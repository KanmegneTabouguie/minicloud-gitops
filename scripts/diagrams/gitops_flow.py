#!/usr/bin/env python3
# pyright: reportArgumentType=false, reportUnusedExpression=false
# (the `diagrams` DSL overloads `>>` for side-effecting edges and types Edge kwargs
#  loosely — both trip Pyright locally but run correctly; see reusable-scripts.md rule 5.)
"""Diagram-as-code: the GitOps delivery & reconcile loop (minicloud-gitops README).

What it draws: the three-responsibility delivery flow — CI builds & proves the
artifact, Kargo promotes it, ArgoCD deploys it — so Git stays the only write path
to the cluster. Solid edges = principal delivery flow; dashed = backing dependency.

Where it runs: locally / in CI with Graphviz installed (`dot`). Not a pip dep.
  pip install -r scripts/diagrams/requirements.txt   # diagrams lib
  brew install graphviz                              # the `dot` binary
  python3 scripts/diagrams/gitops_flow.py            # run from the repo root

Output (committed, both formats per diagrams-as-code.md): docs/diagrams/gitops-flow.{png,svg}
  - PNG → embedded in README.md (self-contained, renders on GitHub with no Graphviz).
  - SVG → post-processed so icon <image> hrefs are base64 data URIs (self-contained,
    leaks no local path — the diagrams-as-code SVG gotcha).

Node fidelity: Kargo has no built-in diagrams icon, so it uses the closest semantic
built-in (Spinnaker = continuous-delivery/promotion); the LABEL is authoritative.
The registry is a generic Storage node labelled ghcr.io. Upgrade fidelity later by
vendoring a PNG + an icon-fallback helper — no change to the flow.
"""

from __future__ import annotations

import base64
import pathlib
import re

from diagrams import Diagram, Edge
from diagrams.custom import Custom
from diagrams.onprem.ci import GithubActions
from diagrams.onprem.cd import Spinnaker
from diagrams.onprem.client import User
from diagrams.onprem.gitops import ArgoCD
from diagrams.onprem.vcs import Git
from diagrams.generic.storage import Storage
from diagrams.k8s.infra import Master

OUTFILE = "docs/diagrams/gitops-flow"  # relative to repo root
ICONS = pathlib.Path(__file__).parent / "icons"


def node(label: str, icon: str, fallback):
    """A branded node: the vendored PNG in icons/ if present, else the closest
    semantic built-in. The LABEL is authoritative — upgrade fidelity later by
    dropping a PNG in icons/ with no flow change (diagrams-as-code.md)."""
    path = ICONS / icon
    return Custom(label, str(path)) if path.exists() else fallback(label)

# Light, high-contrast theme — dark backgrounds hide dashed edges and print badly.
GRAPH_ATTR = {
    "bgcolor": "white",
    "pad": "0.6",
    "nodesep": "0.65",
    "ranksep": "1.0",
    "fontcolor": "#374151",
    "fontsize": "11",
    "label": "\nsolid = principal delivery flow      dashed = backing dependency",
    "labelloc": "b",
}
NODE_ATTR = {"fontsize": "13", "fontcolor": "#111827"}
EDGE_ATTR = {"fontsize": "11", "color": "#374151", "fontcolor": "#374151", "penwidth": "1.6"}

def principal(label: str) -> Edge:
    """A principal delivery-flow edge (solid, blue, bold)."""
    return Edge(label=label, color="#2563eb", penwidth="2.0", fontsize="11", fontcolor="#374151")


def backing(label: str) -> Edge:
    """A backing-dependency edge (dashed, grey)."""
    return Edge(label=label, color="#9ca3af", style="dashed", penwidth="1.4", fontsize="11", fontcolor="#374151")


def build() -> None:
    with Diagram(
        "GitOps delivery & reconcile loop",
        filename=OUTFILE,
        outformat=["png", "svg"],
        show=False,
        direction="LR",
        graph_attr=GRAPH_ATTR,
        node_attr=NODE_ATTR,
        edge_attr=EDGE_ATTR,
    ):
        dev = User("Developer")
        git = Git("Git\n(single source of truth)")
        ci = GithubActions("App CI\ntest · Trivy · cosign · SBOM")
        registry = node("Container Registry\n(ghcr.io, immutable :sha)", "ghcr.png", Storage)
        kargo = node("Kargo\npromote dev → prod", "kargo.png", Spinnaker)
        argo = ArgoCD("ArgoCD\nthe ONLY writer to the cluster")
        cluster = node("k3s cluster\n(dev + prod)", "k3s.png", Master)

        dev >> principal("opens PR\nGPG-signed") >> git
        ci >> principal("builds + pushes :sha") >> registry
        registry >> principal("detects new image") >> kargo
        kargo >> principal("opens a Git PR") >> git
        git >> principal("pull · reconcile") >> argo
        registry >> backing("pulls image") >> argo
        argo >> principal("self-heal · prune") >> cluster


def embed_svg_images(svg_path: pathlib.Path) -> None:
    """Inline every local icon <image xlink:href="/abs/path.png"> as a base64 data URI.

    Graphviz emits absolute local paths for node icons → broken on GitHub and leaks
    the author's filesystem path. Replace each with a self-contained data URI.
    """
    svg = svg_path.read_text(encoding="utf-8")

    def repl(match: re.Match[str]) -> str:
        attr, path = match.group(1), match.group(2)
        p = pathlib.Path(path)
        if not p.is_absolute() or not p.exists():
            return match.group(0)
        data = base64.b64encode(p.read_bytes()).decode("ascii")
        return f'{attr}="data:image/png;base64,{data}"'

    svg = re.sub(r'(xlink:href|href)="([^"]+\.png)"', repl, svg)
    svg_path.write_text(svg, encoding="utf-8")

    leaked = svg.count("/Users/") + svg.count("/opt/") + svg.count("site-packages")
    if leaked:
        raise SystemExit(f"SVG still leaks {leaked} local path(s) — embed failed: {svg_path}")
    print(f"embedded icons → self-contained {svg_path}")


if __name__ == "__main__":
    build()
    embed_svg_images(pathlib.Path(f"{OUTFILE}.svg"))
    print(f"wrote {OUTFILE}.png + {OUTFILE}.svg")
