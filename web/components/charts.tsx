"use client";

import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/** Validated categorical slot 1 (dataviz palette). Every chart here has one series. */
const SERIES = "#257de0";
const GRID = "#e5e7eb";
const INK = "#6b7280";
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
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardAction>
          <Button variant="ghost" size="sm" onClick={() => setTable(!table)} aria-pressed={table}>
            {table ? "Chart" : "Table"}
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent>
        {points.length === 0 ? (
          <p className="py-16 text-center text-sm text-muted-foreground">{empty}</p>
        ) : table ? (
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
                  <TableCell>{point.label}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {point.value}
                    {point.note && <span className="ml-2 text-muted-foreground">{point.note}</span>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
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
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-sm">
      <p className="font-medium">{point.label}</p>
      <p className="text-muted-foreground">
        {valueLabel}: <span className="font-medium text-foreground tabular-nums">{point.value}</span>
        {point.note && <span className="ml-1">({point.note})</span>}
      </p>
    </div>
  );
}

/** Columns from one baseline, at most 24px wide, rounded only at the data end. */
export function Columns({ points, valueLabel }: { points: Point[]; valueLabel: string }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="label" tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} />
        <YAxis allowDecimals={false} tick={TICK} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ fill: "rgba(37,125,224,0.06)" }} content={<Tip valueLabel={valueLabel} />} />
        <Bar dataKey="value" name={valueLabel} fill={SERIES} maxBarSize={24} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Horizontal bars, for categories with long names. */
export function Bars({ points, valueLabel }: { points: Point[]; valueLabel: string }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={points} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }}>
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" allowDecimals={false} tick={TICK} tickLine={false} axisLine={false} />
        <YAxis
          type="category"
          dataKey="label"
          width={150}
          tick={TICK}
          tickLine={false}
          axisLine={{ stroke: GRID }}
        />
        <Tooltip cursor={{ fill: "rgba(37,125,224,0.06)" }} content={<Tip valueLabel={valueLabel} />} />
        <Bar dataKey="value" name={valueLabel} fill={SERIES} maxBarSize={24} radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Trend({ points, valueLabel }: { points: Point[]; valueLabel: string }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={points} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="label" tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} />
        <YAxis allowDecimals={false} tick={TICK} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ stroke: INK, strokeWidth: 1 }} content={<Tip valueLabel={valueLabel} />} />
        <Line
          dataKey="value"
          name={valueLabel}
          stroke={SERIES}
          strokeWidth={2}
          dot={{ r: 4, fill: SERIES, stroke: "#ffffff", strokeWidth: 2 }}
          activeDot={{ r: 5, stroke: "#ffffff", strokeWidth: 2 }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
