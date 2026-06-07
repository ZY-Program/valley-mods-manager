import type { GraphRect } from './types';

export type GraphViewport = {
  width: number;
  height: number;
};

export type GraphPan = {
  x: number;
  y: number;
};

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
