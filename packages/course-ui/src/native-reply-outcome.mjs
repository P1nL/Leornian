export function nativeReplyOutcome(snapshot, turn) {
  if (turn.assistant_text?.trim()) return null;
  const run = snapshot.runs?.find((item) => item.turn_id === turn.id);
  const task = run && snapshot.delivery_tasks?.find((item) => item.run_id === run.id);
  if (run && ['queued', 'running', 'blocked_unknown'].includes(run.status)) return null;
  const messages = {
    waiting_input: '本轮回复等待补充信息，尚未交付正文。',
    waiting_config: '本轮回复等待模型配置，尚未交付正文。请在模型配置中核对后继续。',
    waiting_dependency: '本轮回复正在等待所需资源，正文尚未准备好。',
    blocked_protocol: '本轮回复暂未通过检查，已暂停。',
    failed: '本轮回复未完成。',
    cancelled: '本轮回复已取消，没有已交付的正文。',
    superseded: '本轮回复的绑定已变化，没有交付正文。',
  };
  const status = messages[task?.status] ? task.status : run?.status;
  if (status === 'waiting_config' && ['review_payment_required', 'model_payment_required'].includes(task?.reason_code)) {
    const message = task.reason_code === 'review_payment_required'
      ? '模型服务余额不足，原稿已保存。充值后可从审核继续。'
      : '模型服务余额不足，充值后可继续本次回复。';
    return { status, errorCode: task.reason_code, message };
  }
  if (['blocked_protocol', 'failed'].includes(status) &&
    [task?.reason_code, run?.error_code].includes('delivery_review_incomplete')) {
    return { status, errorCode: 'delivery_review_incomplete', message: '审核未完成，本条回复未发布。' };
  }
  if (messages[status]) return {
    status, message: messages[status],
    ...(task?.required_input?.length ? { requiredInput: task.required_input } : {}),
    ...(run?.error_code ? { errorCode: run.error_code } : {}),
  };
  const steps = turn.thinking_steps ?? [];
  if (run?.status !== 'succeeded' && !turn.completed_at &&
    !(steps.length && !steps.some((step) => step.status === 'running'))) return null;
  return { status: 'empty', message: '本轮没有可显示的回复。' };
}
