import React, { useEffect, useRef, useState } from 'react'

// Favourite rooms of one exam: a select-like button that opens a list of
// checkboxes. The list is position: fixed so the table's scroll box does not
// clip it; it closes on Escape, an outside click, scrolling or resizing.
export default function FavoritesPicker({ exam, choices, roomName, onToggle }) {
  const [open, setOpen] = useState(false)
  const [place, setPlace] = useState(null)
  const buttonRef = useRef(null)
  const panelRef = useRef(null)

  // Every room of the faculty is listed the same way (name and seats, no
  // reasons, no greying) and can be ticked, even a blocked or too small one:
  // the planner only places the exam in a favourite that can hold it. A room
  // no longer in the faculty's list can only be unticked.

  useEffect(() => {
    if (!open) return undefined
    const close = () => setOpen(false)
    const onPointer = (e) => {
      if (!panelRef.current?.contains(e.target) && !buttonRef.current?.contains(e.target)) close()
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        close()
        buttonRef.current?.focus()
      }
    }
    const onScroll = (e) => {
      if (!panelRef.current?.contains(e.target)) close()
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', close)
    }
  }, [open])

  function toggleOpen() {
    if (!open) {
      const rect = buttonRef.current.getBoundingClientRect()
      const below = window.innerHeight - rect.bottom
      setPlace({
        left: Math.max(8, Math.min(rect.left, window.innerWidth - 230)),
        ...(below < 240 ? { bottom: window.innerHeight - rect.top + 4 } : { top: rect.bottom + 4 }),
      })
    }
    setOpen((v) => !v)
  }

  const count = exam.favorites.length
  const summary =
    count === 0 ? 'None' : count === 1 ? roomName(exam.favorites[0]) : `${roomName(exam.favorites[0])} +${count - 1}`

  return (
    <div
      className="ep-favpick"
      onBlur={(e) => {
        // Close when focus moves to another control (Tab). A press on a room's
        // name blurs towards nothing (relatedTarget null) and must not close
        // the list before the click lands; outside clicks close it above.
        if (open && e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setOpen(false)
      }}
    >
      <button
        ref={buttonRef}
        type="button"
        className={'ep-favpick-button' + (count ? ' on' : '')}
        aria-expanded={open}
        aria-label={`Favourite rooms for ${exam.subject}: ${count ? exam.favorites.map(roomName).join(', ') : 'none'}`}
        title={count ? exam.favorites.map(roomName).join(', ') : 'No favourite rooms'}
        onClick={toggleOpen}
      >
        <span className="ep-favpick-star" aria-hidden="true">★</span>
        <span className="ep-favpick-text">{summary}</span>
        <span className="ep-favpick-caret" aria-hidden="true">▾</span>
      </button>
      {open && (
        <div
          ref={panelRef}
          className="ep-favpick-panel"
          role="group"
          aria-label={`Favourite rooms for ${exam.subject}`}
          style={place || undefined}
        >
          {choices.length === 0 ? (
            <p className="ep-favpick-empty">The faculty has no rooms.</p>
          ) : (
            choices.map((room) => {
              const checked = exam.favorites.includes(room.id)
              const disabled = Boolean(room.foreign) && !checked
              return (
                <label key={room.id} className="ep-favpick-option">
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={disabled}
                    onChange={(e) => onToggle(room.id, e.target.checked)}
                  />
                  {room.name}
                  {room.capacity != null ? ` (${room.capacity})` : ''}
                </label>
              )
            })
          )}
        </div>
      )}
    </div>
  )
}
