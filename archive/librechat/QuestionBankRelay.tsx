import { useLayoutEffect, useMemo, useRef } from 'react';
import type { components } from '@leornian/api-contracts';
import { generationMessages } from './generation-relay';
import { ongoing } from './question-bank-data';
import { relayView } from './question-bank-relay/view.mjs';
import { createRelayScore } from './question-bank-relay/score.mjs';
import { mountRelay } from './question-bank-relay/script.js';
import * as bundledMotion from './question-bank-relay/vendor/gsap.min.js';
import './question-bank-relay/style.css';

type Report = components['schemas']['GenerationReport'];

export default function QuestionBankRelay({ report, executable, connected }: { report: Report | null; executable: boolean; connected: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const scene = useRef<ReturnType<typeof mountRelay> | null>(null);
  const score = useMemo(() => createRelayScore(report ? generationMessages(report, executable) : [], executable), [report, executable]);
  const live = !report || ongoing(report.status);
  useLayoutEffect(() => {
    const element = host.current!;
    return () => { scene.current?.destroy(); scene.current = null; element.replaceChildren(); };
  }, []);
  useLayoutEffect(() => {
    if (scene.current) { scene.current.update(score, live, connected); return; }
    const element = host.current!;
    element.innerHTML = relayView;
    const gsap = Reflect.get(bundledMotion, 'gsap') ?? Reflect.get(window, 'gsap');
    scene.current = mountRelay(element.firstElementChild, score, gsap, null, live, connected);
  }, [score, live, connected]);
  return <div className="bank-relay" ref={host} />;
}
