import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { components } from '@leornian/api-contracts';
import { Action, Disclosure } from './LearningUI';
import ApiKeyInput from './CCSApiKeyInput';
import type { ProviderGroup } from './NativeModelProviders';
import { providerGroupLabels } from './NativeModelProviders';
import { modelProtocols } from './model-protocols';
import { nativeRequest } from './native-client.mjs';

type Configuration = components['schemas']['ModelConfiguration'];
type Operation = components['schemas']['ModelProfile']['operation'];
type Protocol = components['schemas']['ModelConnection']['protocol'];
type Mutate = (operation: () => Promise<unknown>, success: string) => Promise<boolean>;

export default function NativeModelCustom({ group, configuration, operations, busy, mutate, close }: {
  group: ProviderGroup; configuration: Configuration; busy: boolean; mutate: Mutate; close: () => void;
  operations?: readonly Operation[];
}) {
  const [label, setLabel] = useState('自定义');
  const [base, setBase] = useState(''), [secret, setSecret] = useState(''), [model, setModel] = useState('');
  const [region, setRegion] = useState('cn-beijing');
  const [operation, setOperation] = useState<Operation>(operations?.[0] ?? (group === 'teaching' ? 'chat' : 'ocr'));
  const allowedProtocols = modelProtocols(configuration).filter((item) => item.operations.includes(operation));
  const [protocolChoice, setProtocol] = useState<Protocol>('chat_completions');
  const protocol = allowedProtocols.find((item) => item.id === protocolChoice)?.id ?? allowedProtocols[0]?.id;
  const [context, setContext] = useState(0), [output, setOutput] = useState(0), [dimensions, setDimensions] = useState(1024);
  const [local, setLocal] = useState(false), [consent, setConsent] = useState(false);
  const keyRequired = protocol !== 'ollama_embedding' || !local;
  const submitting = useRef(false);
  const available = configuration.credential_storage === 'available' &&
    Boolean(configuration.capabilities?.includes('provider-presets.v3'));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy || submitting.current || !available || !protocol || (keyRequired && !secret.trim()) || !model.trim() || !base.trim() || !consent ||
      (operation === 'chat' && (!context || !output || output > context))) return;
    submitting.current = true;
    const apiKey = secret.trim(); setSecret('');
    void mutate(() => nativeRequest('/v1/model-providers/custom', {
      method: 'POST', headers: { 'Idempotency-Key': crypto.randomUUID() },
      body: JSON.stringify({
        group, allow_private_material: true,
        connection: { label: label.trim(), protocol, base_url: base.trim(),
          region: protocol === 'dashscope' ? region : 'custom', local_endpoint: local && protocol !== 'dashscope',
          enabled: true, ...(apiKey ? { api_key: apiKey } : {}) },
        profile: { label: label.trim(), model: model.trim(), operation,
          context_tokens: context, max_output_tokens: output, embedding_dimensions: dimensions },
        expected_mapping_revisions: Object.fromEntries(configuration.mappings.map((item) => [item.role, item.revision])),
      }),
    }), '已保存').then((saved) => { if (saved) close(); })
      .finally(() => { submitting.current = false; });
  };
  return <form className="native-models-form ccs-add-provider" onSubmit={submit} aria-label={`自定义${providerGroupLabels[group]}`}>
    <Action disabled={busy} onClick={close}>返回</Action>
    <h3>自定义{providerGroupLabels[group]}</h3>
    <label>名称<input required maxLength={100} value={label} disabled={busy}
      onChange={(event) => setLabel(event.target.value)} /></label>
    {group === 'material' && <label>用途<select value={operation} disabled={busy}
      onChange={(event) => setOperation(event.target.value as Operation)}>
      {(!operations || operations.includes('ocr')) && <option value="ocr">文字识别</option>}
      {(!operations || operations.includes('embedding')) && <option value="embedding">文本向量</option>}
      {(!operations || operations.includes('rerank')) && <option value="rerank">检索重排</option>}
    </select></label>}
    <label>接口地址<input type="url" required value={base} disabled={busy}
      placeholder="https://" onChange={(event) => setBase(event.target.value)} /></label>
    <ApiKeyInput value={secret} onChange={setSecret} required={keyRequired} disabled={busy || !available} />
    <label>模型<input required maxLength={200} value={model} disabled={busy}
      onChange={(event) => setModel(event.target.value)} /></label>
    {operation === 'chat' && <div className="native-models-field-pair">
      <label>上下文容量<input type="number" required min={1} max={10000000} value={context || ''} disabled={busy}
        onChange={(event) => setContext(event.target.valueAsNumber || 0)} /></label>
      <label>输出上限<input type="number" required min={1} max={context || 2000000} value={output || ''} disabled={busy}
        onChange={(event) => setOutput(event.target.valueAsNumber || 0)} /></label>
    </div>}
    {operation === 'embedding' && <label>向量维度<input type="number" required min={1} max={16384} value={dimensions} disabled={busy}
      onChange={(event) => setDimensions(event.target.valueAsNumber || 0)} /></label>}
    <Disclosure title="接口参数">
      <label>协议<select value={protocol ?? ''} disabled={busy}
        onChange={(event) => setProtocol(event.target.value as Protocol)}>
        {allowedProtocols.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
      </select></label>
      {protocol === 'dashscope' && <label>区域<select value={region} disabled={busy}
        onChange={(event) => setRegion(event.target.value)}>
        <option value="cn-beijing">北京</option><option value="cn-hongkong">香港</option><option value="singapore">新加坡</option><option value="us-virginia">弗吉尼亚</option>
      </select></label>}
      {protocol !== 'dashscope' && <label className="demo-choice"><input type="checkbox" checked={local} disabled={busy}
        onChange={(event) => setLocal(event.target.checked)} />本机接口</label>}
    </Disclosure>
    <label className="demo-choice"><input type="checkbox" checked={consent} disabled={busy || !available}
      onChange={(event) => setConsent(event.target.checked)} />同意发送学习对话与材料，费用由本人承担</label>
    <Action type="submit" busy={busy} disabled={!available || !protocol || (keyRequired && !secret.trim()) || !consent}>保存并启用</Action>
  </form>;
}
