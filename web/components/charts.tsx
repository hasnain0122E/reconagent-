"use client";

import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/** Precision Ledger data palette: Cobalt primary, Teal secondary, crisp slate gridlines. */
const SERIES = "#1d4ed8";
const SERIES_ALT = "#0d9488";
const GRID = "#e2e8f0";
const INK = "#64748b";
const TICK = { fill: INK, fontSize: 12 };

export type Point = { label: string; value: number; note?: string };

/** A chart card with a Chart / Table switch, so no number is shown by the chart alone. */
export function ChartCard({
  title,
  points,
  valueLabel,
  empty,
  children,
}: {
  title: string;
  points: Point[];
  valueLabel: string;
  empty: string;
  children: React.ReactNode;
}) {
  const [table, setTable] = useState(false);
  return (
    <Card>
      <CardHeader className="border-b border-border/60 pb-3">
        <CardTitle className="text-sm font-semibold text-foreground">{title}</CardTitle>
        <CardAction>
          <Button
            variant="outline"
            size="xs"
            onClick={() => setTable(!table)}
            aria-pressed={table}
            className="text-muted-foreground"
          >
            {table ? "Chart" : "Table"}
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="pt-2">
        {points.length === 0 ? (
          <p className="py-16 text-center text-sm text-muted-foreground">{empty}</p>
        ) : table ? (
          <div className="overflow-hidden rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{title}</TableHead>
                  <TableHead className="text-right">{valueLabel}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {points.map((point) => (
                  <TableRow key={point.label}>
                    <TableCell className="font-medium">{point.label}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {point.value}
                      {point.note && (
                        <span className="ml-2 font-mono text-xs text-muted-foreground">
                          {point.note}
                        </span>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : (
          <div className="h-64" role="img" aria-label={`${title} chart`}>
            {children}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Tip({
  active,
  payload,
  valueLabel,
}: {
  active?: boolean;
  payload?: readonly { payload: Point }[];
  valueLabel: string;
}) {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 text-xs shadow-md">
      <p className="font-semibold text-foreground">{point.label}</p>
      <p className="mt-0.5 text-muted-foreground">
        {valueLabel}:{" "}
        <span className="font-semibold text-foreground tabular-nums">{point.value}</span>
        {point.note && <span className="ml-1.5 font-mono text-foreground/80">({point.note})</span>}
      </p>
    </div>
  );
}

/** Columns from one baseline, at most 28px wide, rounded only at the data end. */
export function Columns({ points, valueLabel }: { points: Point[]; valueLabel: string }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
        <CartesianGrid vertical={false} stroke={GRID} strokeDasharray="3 3" />
        <XAxis dataKey="label" tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} />
        <YAxis allowDecimals={false} tick={TICK} tickLine={false} axisLine={false} />
        <Tooltip
          cursor={{ fill: "rgba(29,78,216,0.06)" }}
          content={<Tip valueLabel={valueLabel} />}
        />
        <Bar
          dataKey="value"
          name={valueLabel}
          fill={SERIES}
          maxBarSize={28}
          radius={[5, 5, 0, 0]}
        />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Horizontal bars, for categories with long names. */
export function Bars({ points, valueLabel }: { points: Point[]; valueLabel: string }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={points} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 8 }}>
        <CartesianGrid horizontal={false} stroke={GRID} strokeDasharray="3 3" />
        <XAxis type="number" allowDecimals={false} tick={TICK} tickLine={false} axisLine={false} />
        <YAxis
          type="category"
          dataKey="label"
          width={152}
          tick={TICK}
          tickLine={false}
          axisLine={{ stroke: GRID }}
        />
        <Tooltip
          cursor={{ fill: "rgba(13,148,136,0.07)" }}
          content={<Tip valueLabel={valueLabel} />}
        />
        <Bar
          dataKey="value"
          name={valueLabel}
          fill={SERIES_ALT}
          maxBarSize={22}
          radius={[0, 5, 5, 0]}
        />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Trend({ points, valueLabel }: { points: Point[]; valueLabel: string }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={points} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
        <defs>
          <linearGradient id="reconTrendFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={SERIES} stopOpacity={0.18} />
            <stop offset="100%" stopColor={SERIES} stopOpacity={0.0} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke={GRID} strokeDasharray="3 3" />
        <XAxis dataKey="label" tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} />
        <YAxis allowDecimals={false} tick={TICK} tickLine={false} axisLine={false} />
        <Tooltip
          cursor={{ stroke: "#94a3b8", strokeWidth: 1, strokeDasharray: "3 3" }}
          content={<Tip valueLabel={valueLabel} />}
        />
        <Area
          type="monotone"
          dataKey="value"
          name={valueLabel}
          stroke={SERIES}
          strokeWidth={2.25}
          fill="url(#reconTrendFill)"
          dot={{ r: 3.5, fill: SERIES, stroke: "#ffffff", strokeWidth: 2 }}
          activeDot={{ r: 5, fill: SERIES, stroke: "#ffffff", strokeWidth: 2 }}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
