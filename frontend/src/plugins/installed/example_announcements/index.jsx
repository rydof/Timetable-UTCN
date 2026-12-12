import React, { useState } from 'react'

function AnnouncementsBanner() {
  return (
    <div className="plugin-banner" role="region" aria-label="Campus announcements">
      <span>
        <strong>Campus Announcements:</strong> Example plugin banner is active.
      </span>
    </div>
  )
}

function AnnouncementsTab({ plugin }) {
  const [pingResult, setPingResult] = useState(null)

  const checkBackend = async () => {
    try {
      const res = await fetch('/api/plugins/example_announcements/ping')
      const data = await res.json()
      setPingResult(data.message || JSON.stringify(data))
    } catch {
      setPingResult('Failed to reach plugin backend.')
    }
  }

  return (
    <section className="plugin-tab-panel">
      <h2>{plugin?.name || 'Campus Announcements'}</h2>
      <p>{plugin?.description || 'Example plugin tab.'}</p>
      <button type="button" className="nav-btn" onClick={checkBackend}>
        Test backend endpoint
      </button>
      {pingResult && <p role="status">{pingResult}</p>}
    </section>
  )
}

export default {
  id: 'example_announcements',
  navTab: {
    id: 'example_announcements',
    label: 'Announcements',
    icon: 'info'
  },
  TabComponent: AnnouncementsTab,
  slots: {
    'main-top': AnnouncementsBanner
  }
}
