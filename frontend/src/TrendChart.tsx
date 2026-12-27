import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { integer, money, type Point } from './api'

export default function TrendChart({ data, currency }: { data: Point[]; currency?: string }) {
  const format = (value: number) => currency ? money(value, currency) : integer(value)
  return <div className="chart"><ResponsiveContainer width="100%" height={200}><AreaChart data={data} margin={{ left: 2, right: 10, top: 15 }}>
    <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="4 5" />
    <XAxis dataKey="name" tickFormatter={value => value.slice(5)} tickLine={false} axisLine={false} tick={{ fill: 'var(--muted)', fontSize: 11 }} />
    <YAxis allowDecimals={false} tickFormatter={format} tickLine={false} axisLine={false} tick={{ fill: 'var(--muted)', fontSize: 11 }} width={currency ? 100 : 30} />
    <Tooltip formatter={value => typeof value === 'number' ? format(value) : '—'} contentStyle={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8 }} />
    <Area type="linear" dataKey="value" stroke="var(--accent)" fill="var(--accent)" fillOpacity={0.12} strokeWidth={2} isAnimationActive={false} />
  </AreaChart></ResponsiveContainer></div>
}
