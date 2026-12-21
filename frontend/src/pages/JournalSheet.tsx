import { useEffect, useRef, useState } from 'react'
import { SheetClose, SheetHandle } from '../components/SheetControls'
import type { JournalEntry } from '../types/journal'
import type { Quest } from '../types/quest'
import { RATING_FACES } from '../lib/ratingFaces'

const MAX_PHOTO_BYTES = 1024 * 1024
const MAX_PHOTO_EDGE = 1400

function dataUrlBytes(dataUrl: string): number {
  const base64 = dataUrl.split(',')[1] ?? ''
  return Math.ceil((base64.length * 3) / 4)
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = reject
    image.src = src
  })
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') resolve(reader.result)
      else reject(new Error('Could not read image.'))
    }
    reader.onerror = reject
    reader.readAsDataURL(file)
  })
}

async function resizePhoto(file: File): Promise<string> {
  const original = await readFileAsDataUrl(file)
  const image = await loadImage(original)
  const scale = Math.min(1, MAX_PHOTO_EDGE / Math.max(image.width, image.height))
  const width = Math.max(1, Math.round(image.width * scale))
  const height = Math.max(1, Math.round(image.height * scale))
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height

  const context = canvas.getContext('2d')
  if (!context) throw new Error('Could not resize image.')
  context.drawImage(image, 0, 0, width, height)

  // TODO: move to backend storage post-v1. Base64 photos in localStorage do not scale.
  return canvas.toDataURL('image/jpeg', 0.82)
}

export function JournalSheet({
  quest,
  onSave,
  onCancel,
  initialEntry,
  mode = 'create',
  onDelete,
}: {
  quest: Quest
  /** `alsoSend`: the box was ticked for this memory. Always false in edit
   * mode, where there is no box. */
  onSave: (entry: JournalEntry, alsoSend: boolean) => void
  onCancel: () => void
  initialEntry?: JournalEntry
  mode?: 'create' | 'edit'
  onDelete?: () => void
}) {
  const [rating, setRating] = useState<number | null>(
    initialEntry?.rating ?? null,
  )
  const [photos, setPhotos] = useState<string[]>(initialEntry?.photos ?? [])
  const [note, setNote] = useState(initialEntry?.note ?? '')
  // Starts unticked every time; a past choice is never remembered.
  const [alsoSend, setAlsoSend] = useState(false)
  const [processingPhotos, setProcessingPhotos] = useState(false)
  const [toast, setToast] = useState<string | null>(null)
  const toastTimer = useRef<number | null>(null)

  useEffect(() => {
    document.body.style.overflow = 'hidden'
    return () => {
      if (toastTimer.current) window.clearTimeout(toastTimer.current)
      document.body.style.overflow = ''
    }
  }, [])

  const showToast = (message: string) => {
    setToast(message)
    if (toastTimer.current) window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(null), 2400)
  }

  const handlePhotoChange = async (files: FileList | null) => {
    if (!files?.length) return
    setProcessingPhotos(true)
    const accepted: string[] = []
    let rejected = 0

    for (const file of Array.from(files)) {
      try {
        const resized = await resizePhoto(file)
        if (dataUrlBytes(resized) > MAX_PHOTO_BYTES) {
          rejected += 1
          continue
        }
        accepted.push(resized)
      } catch {
        rejected += 1
      }
    }

    if (accepted.length > 0) setPhotos((current) => [...current, ...accepted])
    if (rejected > 0) {
      showToast('Some photos were too large after resize. Keep each under 1MB.')
    }
    setProcessingPhotos(false)
  }

  const handleSave = () => {
    if (rating == null) return
    onSave(
      {
        questId: quest.id,
        completedAt: initialEntry?.completedAt ?? new Date().toISOString(),
        rating,
        photos,
        note: note.trim(),
      },
      mode === 'create' && alsoSend,
    )
  }

  const removePhoto = (index: number) => {
    setPhotos((current) => current.filter((_, i) => i !== index))
  }

  return (
    <div className="journal-sheet-overlay" role="presentation">
      <button
        type="button"
        className="journal-sheet-backdrop"
        aria-label="Close journal sheet"
        onClick={onCancel}
      />
      <section
        className="journal-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="journal-sheet-title"
      >
        <SheetHandle className="journal-sheet-handle" onClose={onCancel} />
        <SheetClose onClose={onCancel} />
        <header className="journal-sheet-header">
          <p className="journal-sheet-eyebrow">
            {mode === 'edit' ? 'Edit memory' : 'Quest complete'}
          </p>
          <h2 id="journal-sheet-title">
            {mode === 'edit' ? 'Update your memory' : 'Capture the memory'}
          </h2>
          <p>{quest.title}</p>
        </header>

        <div className="journal-field">
          <span className="journal-field-label">How did it feel?</span>
          <div className="journal-rating-row" role="radiogroup" aria-label="Overall rating">
            {RATING_FACES.map((face, index) => {
              const value = index + 1
              return (
                <button
                  key={face}
                  type="button"
                  className={`journal-rating-btn${rating === value ? ' journal-rating-btn--active' : ''}`}
                  role="radio"
                  aria-checked={rating === value}
                  onClick={() => setRating(value)}
                >
                  {face}
                </button>
              )
            })}
          </div>
        </div>

        <div className="journal-field">
          <label className="journal-upload">
            <span className="journal-field-label">Photos (optional)</span>
            <span className="journal-upload-box">
              {processingPhotos ? 'Resizing photos...' : 'Add photos'}
            </span>
            <input
              type="file"
              accept="image/*"
              multiple
              disabled={processingPhotos}
              onChange={(event) => handlePhotoChange(event.currentTarget.files)}
            />
          </label>
          {photos.length > 0 && (
            <div className="journal-photo-preview-row">
              {photos.map((photo, index) => (
                <div
                  key={`${photo.slice(0, 32)}-${index}`}
                  className="journal-photo-preview"
                >
                  <img src={photo} alt="" />
                  <button
                    type="button"
                    className="journal-photo-remove"
                    aria-label="Remove photo"
                    onClick={() => removePhoto(index)}
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <label className="journal-field">
          <span className="journal-field-label">One-line note (optional)</span>
          <input
            className="journal-note-input"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            maxLength={120}
            placeholder="What should you remember?"
          />
        </label>

        {mode === 'create' && (
          <label className="journal-send" htmlFor="journal-send-box">
            <input
              id="journal-send-box"
              type="checkbox"
              checked={alsoSend}
              aria-labelledby="journal-send-label"
              aria-describedby="journal-send-hint"
              onChange={(event) => setAlsoSend(event.target.checked)}
            />
            <span className="journal-send-text">
              <span id="journal-send-label" className="journal-send-label">
                Also send this to MoodyEat
              </span>
              <span id="journal-send-hint" className="journal-send-hint">
                Our team gets your rating and note, to make better plans. Your
                photos stay on this device. Please leave out names and phone
                numbers.
              </span>
            </span>
          </label>
        )}

        {mode === 'edit' && initialEntry?.sentToTeam && (
          <p className="journal-sent-note">
            You sent this to MoodyEat when you saved it. Changes here stay on
            this device.
          </p>
        )}

        <button
          type="button"
          className="journal-save-btn"
          disabled={rating == null || processingPhotos}
          onClick={handleSave}
        >
          {mode === 'edit' ? 'Save changes' : 'Save memory'}
        </button>
        <button type="button" className="journal-cancel-btn" onClick={onCancel}>
          {mode === 'edit' ? 'Cancel' : 'Not now'}
        </button>
        {mode === 'edit' && onDelete && (
          <button
            type="button"
            className="journal-delete-btn"
            onClick={onDelete}
          >
            Delete memory
          </button>
        )}
      </section>

      {toast && (
        <div className="saved-toast" role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </div>
  )
}
