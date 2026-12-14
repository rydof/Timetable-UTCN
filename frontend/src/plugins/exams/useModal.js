import { useEffect, useRef } from 'react'

const FOCUSABLE =
  'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])'

// Shared modal behavior: marks background siblings inert, traps Tab inside the
// dialog, handles Escape, and restores focus safely on close (even if the
// opener button was removed from the DOM).
export function useModal(boxRef, onClose, { initialFocusRef, initialFocusSelector, capture = false } = {}) {
  const closeRef = useRef(onClose)
  closeRef.current = onClose

  useEffect(() => {
    const opener = document.activeElement
    const overlay = boxRef.current?.closest('.ep-overlay')
    const inerted = []
    if (overlay && overlay.parentElement) {
      for (const child of overlay.parentElement.children) {
        if (child !== overlay && !child.inert) {
          child.inert = true
          inerted.push(child)
        }
      }
    }
    if (initialFocusRef?.current) initialFocusRef.current.focus()
    else if (initialFocusSelector) boxRef.current?.querySelector(initialFocusSelector)?.focus()

    const onKey = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented) {
        if (capture) {
          e.preventDefault()
          e.stopPropagation()
        }
        closeRef.current()
        return
      }
      if (e.key !== 'Tab' || !boxRef.current) return
      const items = [...boxRef.current.querySelectorAll(FOCUSABLE)]
      if (!items.length) return
      if (capture) e.stopPropagation()
      const [first, last] = [items[0], items[items.length - 1]]
      if (e.shiftKey && (document.activeElement === first || !boxRef.current.contains(document.activeElement))) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && (document.activeElement === last || !boxRef.current.contains(document.activeElement))) {
        e.preventDefault()
        first.focus()
      }
    }

    const target = capture ? window : document
    target.addEventListener('keydown', onKey, capture)
    return () => {
      target.removeEventListener('keydown', onKey, capture)
      for (const el of inerted) el.inert = false
      if (opener && opener.isConnected) opener.focus?.()
      else {
        const fallback = document.querySelector('.ep-dialog ' + FOCUSABLE)
        fallback?.focus?.()
      }
    }
  }, [boxRef, initialFocusRef, initialFocusSelector, capture])
}

// Dismisses a modal only when both mousedown and mouseup land on the backdrop.
export function useBackdropDismiss(onClose) {
  const pressedOutside = useRef(false)
  return {
    onMouseDown: (e) => {
      pressedOutside.current = e.target === e.currentTarget
    },
    onMouseUp: (e) => {
      if (pressedOutside.current && e.target === e.currentTarget) onClose()
      pressedOutside.current = false
    }
  }
}
