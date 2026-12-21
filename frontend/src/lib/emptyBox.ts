/** True while a box is one flat colour. `pixels` is RGBA, as a canvas gives
 * it; the green of it is enough to tell. */
export function isEmptyBox(pixels: ArrayLike<number>): boolean {
  let low = 255
  let high = 0
  for (let i = 1; i < pixels.length; i += 4) {
    low = Math.min(low, pixels[i])
    high = Math.max(high, pixels[i])
  }
  return high - low < 24
}
