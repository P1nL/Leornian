import type { components } from '@leornian/api-contracts';

type Configuration = components['schemas']['ModelConfiguration'];
type Option = components['schemas']['ModelProtocolOption'];
type Protocol = Option['id'];

const legacy: Option[] = [
  { id: 'chat_completions', label: 'OpenAI Chat Completions', operations: ['chat', 'ocr', 'embedding'] },
  { id: 'dashscope', label: 'DashScope', operations: ['chat', 'ocr', 'embedding', 'rerank'] },
  { id: 'cohere_v2', label: 'Cohere v2', operations: ['rerank'] },
];

export function modelProtocols(configuration: Configuration) {
  return configuration.protocols ?? legacy;
}

export function modelOperations(configuration: Configuration, protocol: Protocol) {
  return modelProtocols(configuration).find((item) => item.id === protocol)?.operations ?? [];
}
