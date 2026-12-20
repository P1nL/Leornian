import { act, cleanup, render, screen } from '@testing-library/react';
import { createRef } from 'react';
import { afterEach, expect, test, vi } from 'vitest';
import { Expand, Popup } from '../deeptutor/web/leornian/Expand';

afterEach(cleanup);

function exitTransition(node: HTMLElement, transitionProperty: string) {
  let complete!: () => void;
  const finished = new Promise<void>(resolve => { complete = resolve; });
  Object.defineProperty(node, 'getAnimations', { value: () => [{ transitionProperty, finished }] });
  return () => act(async () => { complete(); });
}

test('a disclosure lazy-mounts its content and makes it inert during the exit', async () => {
  const body = vi.fn(() => <button>Details</button>);
  const view = render(<Expand open={false} data-testid="disclosure">{body}</Expand>);
  const disclosure = screen.getByTestId('disclosure');
  expect(body).not.toHaveBeenCalled();

  view.rerender(<Expand open data-testid="disclosure">{body}</Expand>);
  expect(screen.getByRole('button', { name: 'Details' })).toBeTruthy();
  const finish = exitTransition(disclosure, 'grid-template-rows');

  view.rerender(<Expand open={false} data-testid="disclosure">{body}</Expand>);
  expect(disclosure.hasAttribute('inert')).toBe(true);
  expect(screen.queryByRole('button', { name: 'Details' })).toBeNull();
  expect(screen.getByText('Details')).toBeTruthy();

  await finish();
  expect(screen.queryByText('Details')).toBeNull();
});

test('a popup forwards its ref and a rapid reopen cancels the pending removal', async () => {
  const ref = createRef<HTMLDivElement>();
  const view = render(<Popup open ref={ref} role="menu">Workspace</Popup>);
  const menu = screen.getByRole('menu');
  expect(ref.current).toBe(menu);
  const finish = exitTransition(menu, 'opacity');

  view.rerender(<Popup open={false} ref={ref} role="menu">Workspace</Popup>);
  expect(menu.hasAttribute('inert')).toBe(true);
  expect(screen.queryByRole('menu')).toBeNull();

  view.rerender(<Popup open ref={ref} role="menu">Workspace</Popup>);
  await finish();
  expect(screen.getByRole('menu')).toBe(menu);
  expect(menu.hasAttribute('inert')).toBe(false);
});

test('a popup unmounts immediately when no transition is running', () => {
  const view = render(<Popup open role="menu">Workspace</Popup>);
  view.rerender(<Popup open={false} role="menu">Workspace</Popup>);
  expect(screen.queryByText('Workspace')).toBeNull();
});
