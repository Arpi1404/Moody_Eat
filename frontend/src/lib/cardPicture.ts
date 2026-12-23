import { toSvg } from 'html-to-image'
import { isEmptyBox } from './emptyBox'

type CardOptions = NonNullable<Parameters<typeof toSvg>[1]> & {
  width: number
  height: number
  backgroundColor: string
}

const REDRAW_MS = 100
const MOST_DRAWINGS = 20

/** The story card as a picture.
 *
 * Safari, so every browser on an iPhone, draws the card before the photos and
 * fonts inside it are ready: the first drawing has an empty box for each
 * photo. A moment later they are, so the same card is drawn again until every
 * photo is there. */
export async function drawCard(
  card: HTMLElement,
  options: CardOptions,
): Promise<HTMLCanvasElement> {
  const image = new Image()
  image.src = await toSvg(card, options)
  await image.decode()

  const canvas = document.createElement('canvas')
  canvas.width = options.width
  canvas.height = options.height
  const context = canvas.getContext('2d', { willReadFrequently: true })
  if (!context) throw new Error('No canvas to draw the card on.')

  const corner = card.getBoundingClientRect()
  const scale = options.width / corner.width
  // The middle of each photo, clear of its rounded corners.
  const photos = [...card.querySelectorAll('img')]
    .filter((photo) => photo.complete && photo.naturalWidth > 0)
    .map((photo) => {
      const box = photo.getBoundingClientRect()
      return {
        x: (box.left - corner.left + box.width / 4) * scale,
        y: (box.top - corner.top + box.height / 4) * scale,
        width: (box.width / 2) * scale,
        height: (box.height / 2) * scale,
      }
    })

  for (let drawings = 1; ; drawings += 1) {
    context.fillStyle = options.backgroundColor
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    const missing = photos.some(({ x, y, width, height }) =>
      isEmptyBox(context.getImageData(x, y, width, height).data),
    )
    // Twice at the least: a font that came late leaves no empty box.
    if ((drawings > 1 && !missing) || drawings === MOST_DRAWINGS) return canvas
    await new Promise((resolve) => window.setTimeout(resolve, REDRAW_MS))
  }
}
