import { useState } from 'react'
import MembersTab from './MembersTab'
import SecurityTab from './SecurityTab'
import BillingTab from './BillingTab'

export default function SettingsPage() {
  const [tab, setTab] = useState('members')
  const tabs = [['members', 'Members'], ['billing', 'Billing'], ['security', 'Security']]
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <div className="flex gap-1 border-b border-slate-200">
        {tabs.map(([id, label]) => (
          <button key={id} onClick={() => setTab(id)}
            className={`px-3 py-2 text-sm ${tab === id ? 'border-b-2 border-slate-900 font-medium' : 'text-slate-500'}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'members' ? <MembersTab /> : tab === 'billing' ? <BillingTab /> : <SecurityTab />}
    </section>
  )
}
