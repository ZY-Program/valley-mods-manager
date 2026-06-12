import type { GraphRect } from './types';

export type GraphViewport = {
  width: number;
  height: number;
};

export type GraphPan = {
  x: number;
  y: number;
};

export type GraphViewTransform = {
  zoom: number;
  pan: GraphPan;
};

export type GraphFitOptions = {
  insetX?: number;
  insetY?: number;
  rightInset?: number;
  bottomInset?: number;
  minZoom?: number;
  maxZoom?: number;
};

export const MIN_GRAPH_ZOOM = 0.48;
export const FIT_GRAPH_MIN_ZOOM = 0.56;
export const MAX_GRAPH_ZOOM = 2.2;
export const DEFAULT_GRAPH_INSET = { x: 52, y: 34 };

export function centerPanForRect(
  rect: Pick<GraphRect, 'center_x' | 'center_y'>,
  viewport: GraphViewport,
  zoom: number,
): GraphPan {
  return {
    x: viewport.width / 2 - rect.center_x * zoom,
    y: viewport.height / 2 - rect.center_y * zoom,
  };
}

export function clampGraphZoom(zoom: number, minZoom = MIN_GRAPH_ZOOM, maxZoom = MAX_GRAPH_ZOOM) {
  return Math.min(maxZoom, Math.max(minZoom, zoom));
}

export function fitGraphViewForRects(
  rects: Pick<GraphRect, 'x' | 'y' | 'width' | 'height'>[],
  viewport: GraphViewport,
  options: GraphFitOptions = {},
): GraphViewTransform {
  const insetX = options.insetX ?? DEFAULT_GRAPH_INSET.x;
  const insetY = options.insetY ?? DEFAULT_GRAPH_INSET.y;
  const rightInset = options.rightInset ?? 72;
  const bottomInset = options.bottomInset ?? 48;
  const minZoom = options.minZoom ?? FIT_GRAPH_MIN_ZOOM;
  const maxZoom = options.maxZoom ?? 1;

  if (!rects.length || viewport.width <= 0 || viewport.height <= 0) {
    return { zoom: clampGraphZoom(1, minZoom, maxZoom), pan: { x: insetX, y: insetY } };
  }

  const minX = Math.min(...rects.map((rect) => rect.x));
  const minY = Math.min(...rects.map((rect) => rect.y));
  const maxX = Math.max(...rects.map((rect) => rect.x + rect.width));
  const maxY = Math.max(...rects.map((rect) => rect.y + rect.height));
  const contentWidth = Math.max(1, maxX - minX);
  const contentHeight = Math.max(1, maxY - minY);
  const availableWidth = Math.max(1, viewport.width - insetX - rightInset);
  const availableHeight = Math.max(1, viewport.height - insetY - bottomInset);
  const fitZoom = Math.min(availableWidth / contentWidth, availableHeight / contentHeight, maxZoom);
  const zoom = clampGraphZoom(fitZoom, minZoom, maxZoom);

  return {
    zoom,
    pan: {
      x: insetX - minX * zoom,
      y: insetY - minY * zoom,
    },
  };
}
