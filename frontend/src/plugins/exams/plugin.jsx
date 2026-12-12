import React, { Suspense } from 'react'

const ExamsApp = React.lazy(() => import('./ExamsApp'))

function LazyExams() {
  return (
    <Suspense fallback={<div className="ep-empty"><p>Loading…</p></div>}>
      <ExamsApp />
    </Suspense>
  )
}

export default {
  id: 'exams',
  label: 'Exams',
  icon: 'check',
  order: 10,
  Component: LazyExams
}
