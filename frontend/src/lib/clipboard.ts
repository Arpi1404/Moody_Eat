/** Whether the text really reached the clipboard: a browser refuses when the
 * tap that asked for it was too long ago. */
export async function copyToClipboard(text: string): Promise<boolean> {
  if (!navigator.clipboard?.writeText) return false

  const timeout = new Promise<boolean>((resolve) => {
    window.setTimeout(() => resolve(false), 800)
  })

  return Promise.race([
    navigator.clipboard.writeText(text).then(
      () => true,
      () => false,
    ),
    timeout,
  ])
}
