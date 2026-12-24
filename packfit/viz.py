"""Plotly 3D view of boxes inside a carton."""
from __future__ import annotations

import plotly.graph_objects as go

from .domain import Dims
from .packing import CLEARANCE_CM, Placement

PALETTE = ['#257DE0', '#F47230', '#00B894', '#B692F6', '#FDB022', '#F97066', '#667085']


def _cuboid(p: Placement, color: str, name: str, show: bool) -> go.Mesh3d:
    x0, y0, z0, x1, y1, z1 = p.x, p.y, p.z, p.x + p.l, p.y + p.w, p.z + p.h
    xs = [x0, x1, x1, x0, x0, x1, x1, x0]
    ys = [y0, y0, y1, y1, y0, y0, y1, y1]
    zs = [z0, z0, z0, z0, z1, z1, z1, z1]
    i = [0, 0, 4, 4, 0, 0, 1, 1, 2, 2, 3, 3]
    j = [1, 2, 5, 6, 1, 5, 2, 6, 3, 7, 0, 4]
    k = [2, 3, 6, 7, 5, 4, 6, 5, 7, 6, 4, 7]
    return go.Mesh3d(x=xs, y=ys, z=zs, i=i, j=j, k=k, color=color, opacity=0.85,
                     flatshading=True, name=name, showlegend=show, hoverinfo='name')


def _box_lines(x0, y0, z0, x1, y1, z1) -> tuple[list, list, list]:
    pts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z0), (x0, y0, z1),
           (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (x0, y0, z1), None, (x1, y0, z0), (x1, y0, z1),
           None, (x1, y1, z0), (x1, y1, z1), None, (x0, y1, z0), (x0, y1, z1), None]
    xs, ys, zs = [], [], []
    for p in pts:
        xs.append(None if p is None else p[0])
        ys.append(None if p is None else p[1])
        zs.append(None if p is None else p[2])
    return xs, ys, zs


def _edges(x1: float, y1: float, z1: float, color='#B54708') -> go.Scatter3d:
    xs, ys, zs = _box_lines(0, 0, 0, x1, y1, z1)
    return go.Scatter3d(x=xs, y=ys, z=zs, mode='lines', line=dict(color=color, width=5),
                        name='外箱', hoverinfo='skip')


def packing_figure(carton: Dims, placements: list[Placement], names: dict[str, str] | None = None,
                   height: int = 420) -> go.Figure:
    """`names` maps SKU to display name; its order fixes the colour of each SKU."""
    names = names or {}
    gap = CLEARANCE_CM / 2
    placements = [Placement(p.label, p.x + gap, p.y + gap, p.z, p.l, p.w, p.h) for p in placements]
    fig = go.Figure()
    fig.add_trace(_edges(carton.l, carton.w, carton.h))
    order = list(names) + [p.label for p in placements if p.label not in names]
    colors = {label: PALETTE[i % len(PALETTE)] for i, label in enumerate(dict.fromkeys(order))}
    seen: set[str] = set()
    for p in placements:
        fig.add_trace(_cuboid(p, colors[p.label], names.get(p.label, p.label) or '彩盒', p.label not in seen))
        seen.add(p.label)
    if placements:
        xs, ys, zs = [], [], []
        for p in placements:
            a, b, c = _box_lines(p.x, p.y, p.z, p.x + p.l, p.y + p.w, p.z + p.h)
            xs += a; ys += b; zs += c
        fig.add_trace(go.Scatter3d(x=xs, y=ys, z=zs, mode='lines', showlegend=False,
                                   line=dict(color='#1D2939', width=2), hoverinfo='skip'))
    m = max(carton.l, carton.w, carton.h)
    fig.update_layout(
        height=height, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation='h', y=1.02),
        scene=dict(xaxis=dict(range=[0, m], title='長 cm'), yaxis=dict(range=[0, m], title='寬 cm'),
                   zaxis=dict(range=[0, m], title='高 cm'), aspectmode='cube',
                   camera=dict(eye=dict(x=1.6, y=-1.5, z=1.1))),
        paper_bgcolor='white')
    return fig
