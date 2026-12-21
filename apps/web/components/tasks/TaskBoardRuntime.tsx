'use client'

import { useEffect, type ReactNode } from 'react'
import { usePathname } from 'next/navigation'
import { startTaskBoardSync } from '@/lib/task-board-store'

export default function TaskBoardRuntime({ children }: { children: ReactNode }) {
  const course = usePathname()?.startsWith('/programming/')
  useEffect(() => startTaskBoardSync({ stream: !course }), [course])
  return children
}
