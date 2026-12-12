import React, { useState } from 'react'
import {
  render,
  screen,
  fireEvent,
  waitFor,
  cleanup
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  PluginProvider,
  PluginNavTabs,
  PluginActiveTab,
  PluginSlot,
  PluginErrorBoundary
} from '../plugins/PluginContext'
import PluginManagerPanel from '../plugins/PluginManagerPanel'
import { registerPlugin, unregisterPlugin } from '../plugins/registry'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('Frontend plugin system', () => {
  it('renders nothing for disabled plugins', () => {
    render(
      <PluginProvider
        initialPlugins={[
          { id: 'example_announcements', name: 'Campus Announcements', enabled: false }
        ]}
      >
        <PluginNavTabs activeTab="schedule" onSelectTab={() => {}} />
        <PluginSlot name="main-top" />
      </PluginProvider>
    )
    expect(screen.queryByRole('button', { name: 'Announcements' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Campus announcements' })).toBeNull()
  })

  it('renders nav tab, active tab, and slot when enabled', () => {
    function Harness() {
      const [tab, setTab] = useState('schedule')
      return (
        <PluginProvider
          initialPlugins={[
            {
              id: 'example_announcements',
              name: 'Campus Announcements',
              description: 'Example plugin',
              enabled: true
            }
          ]}
        >
          <PluginNavTabs activeTab={tab} onSelectTab={setTab} />
          <PluginSlot name="main-top" />
          <PluginActiveTab activeTab={tab} onFallback={setTab} />
        </PluginProvider>
      )
    }

    render(<Harness />)
    expect(screen.getByRole('region', { name: 'Campus announcements' })).toBeTruthy()
    const navBtn = screen.getByRole('button', { name: 'Announcements' })
    fireEvent.click(navBtn)
    expect(screen.getByRole('button', { name: 'Test backend endpoint' })).toBeTruthy()
  })

  it('isolates plugin render errors with PluginErrorBoundary', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    function Broken() {
      throw new Error('boom')
    }
    registerPlugin({
      id: 'broken_test',
      slots: { 'main-top': Broken }
    })
    try {
      render(
        <PluginProvider
          initialPlugins={[{ id: 'broken_test', name: 'Broken', enabled: true }]}
        >
          <div>Host content</div>
          <PluginSlot name="main-top" />
        </PluginProvider>
      )
      expect(screen.getByText('Host content')).toBeTruthy()
      expect(screen.getByRole('alert').textContent).toContain('broken_test')
    } finally {
      unregisterPlugin('broken_test')
      spy.mockRestore()
    }
  })

  it('loads and toggles plugins in PluginManagerPanel', async () => {
    const plugin = {
      id: 'example_announcements',
      name: 'Campus Announcements',
      description: 'Example plugin',
      version: '1.0.0',
      enabled: false,
      has_backend: true,
      has_frontend: true
    }
    global.fetch = vi.fn(async (url, init) => {
      if (String(url).endsWith('/admin/api/plugins')) {
        return { ok: true, json: async () => ({ plugins: [plugin] }) }
      }
      if (String(url).endsWith('/toggle') && init?.method === 'POST') {
        return {
          ok: true,
          json: async () => ({ plugin: { ...plugin, enabled: true } })
        }
      }
      return { ok: false, json: async () => ({}) }
    })

    render(<PluginManagerPanel />)
    const toggle = await screen.findByRole('switch', {
      name: 'Toggle Campus Announcements'
    })
    expect(toggle.getAttribute('aria-checked')).toBe('false')
    fireEvent.click(toggle)
    await waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )
  })
})
