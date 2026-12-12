import React from 'react'
import { STATUS_HELP, STATUS_LABEL } from './examLib'

// Confirmed / Draft / Not scheduled / Not planned yet, with what it means on hover.
export default function StatusBadge({ status, reason }) {
  return (
    <span className={`ep-status ${status}`} title={reason || STATUS_HELP[status]}>
      {STATUS_LABEL[status]}
    </span>
  )
}
