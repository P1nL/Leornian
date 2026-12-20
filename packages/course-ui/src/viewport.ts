import { useMediaQuery, useRemScale } from '@librechat/client';

export const scaledMaxWidthQuery = (width: number, remScale: number) =>
  `(max-width: ${width * remScale}px)`;

export function useScaledMaxWidth(width: number) {
  const scale = useRemScale();
  return useMediaQuery(scaledMaxWidthQuery(width, scale));
}
