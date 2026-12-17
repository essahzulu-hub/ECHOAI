const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

export function shortTime(iso: string): string {
  const then = new Date(iso).getTime();
  const diff = Math.max(0, Date.now() - then);
  const min = Math.floor(diff / 60000);
  if (min < 1) return 'now';
  if (min < 60) return `${min}min`;
  const h = Math.floor(min / 60);
  if (h < 24) return `${h}h`;
  const d = Math.floor(h / 24);
  if (d < 7) return `${d}d`;
  const date = new Date(iso);
  return `${date.getDate()} ${MONTHS[date.getMonth()].slice(0, 3)}`;
}

export function clockTime(iso: string): string {
  const date = new Date(iso);
  const h = date.getHours();
  const m = date.getMinutes().toString().padStart(2, '0');
  const suffix = h >= 12 ? 'PM' : 'AM';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${m} ${suffix}`;
}

export function dayLabel(iso: string): string {
  const date = new Date(iso);
  const now = new Date();
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const isYesterday =
    date.getFullYear() === yesterday.getFullYear() &&
    date.getMonth() === yesterday.getMonth() &&
    date.getDate() === yesterday.getDate();

  const base = `${date.getDate()} ${MONTHS[date.getMonth()]}`;
  if (sameDay) return `Today, ${base}`;
  if (isYesterday) return `Yesterday, ${base}`;
  if (date.getFullYear() !== now.getFullYear()) return `${base} ${date.getFullYear()}`;
  return base;
}

export function sameDay(a: string, b: string): boolean {
  const da = new Date(a);
  const db = new Date(b);
  return (
    da.getFullYear() === db.getFullYear() &&
    da.getMonth() === db.getMonth() &&
    da.getDate() === db.getDate()
  );
}

export function firstName(name: string | null | undefined): string {
  const n = (name ?? '').trim();
  if (!n) return 'User';
  return n.split(/\s+/)[0];
}

export function nameOf(profile: Profile | null | undefined): string {
  if (!profile) return 'User';
  return profile.display_name || profile.username || 'User';
}

export function previewText(body: string, kind: string): string {
  if (kind === 'image') return 'Photo';
  if (kind === 'audio') return 'Voice message';
  if (kind === 'file') return 'File';
  return body.replace(/\s+/g, ' ').trim();
}

// Deterministic placeholder presence until a presence table exists.
export function isOnline(userId: string | undefined | null): boolean {
  if (!userId) return false;
  let sum = 0;
  for (let i = 0; i < userId.length; i += 1) sum += userId.charCodeAt(i);
  return sum % 4 !== 0;
}

import type { Profile } from '../types';
