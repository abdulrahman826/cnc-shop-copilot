/**
 * CNC Shop Copilot - Generate PDF
 *
 * n8n workflow ID: WuYOBgwEJ1GiJaLo
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/WuYOBgwEJ1GiJaLo
 *
 * Chat-driven quotation PDF retrieval. Confirms the quotation exists via
 * GET /api/v1/quotations/{number}, then calls
 * POST /api/v1/quotations/{number}/pdf, which is expected to return
 * { pdf_url } once Phase 7 implements ReportLab-based PDF generation.
 *
 * IMPORTANT: /api/v1/quotations/{number}/pdf does not exist yet (Phase 7
 * dependency). This workflow will 404 on that call until Phase 7 lands --
 * that is expected, not a bug in this workflow.
 *
 * See new-quotation.ts for required environment variable / credentials.
 */

import { workflow, node, trigger, sticky, newCredential, languageModel, memory, tool, fromAi, expr } from '@n8n/workflow-sdk';

const chatTrigger = trigger({
  type: '@n8n/n8n-nodes-langchain.chatTrigger',
  version: 1.4,
  config: {
    name: 'Employee Chat (test stand-in for WhatsApp)',
    parameters: {
      public: false,
      options: { responseMode: 'streaming', title: 'CNC Shop Copilot', subtitle: 'Get a quotation PDF.' }
    }
  },
  output: [{ chatInput: 'Send me the PDF for Q-2026-0100', sessionId: 'abc-123' }]
});

const openAiModel = languageModel({
  type: '@n8n/n8n-nodes-langchain.lmChatOpenAi',
  version: 1.3,
  config: {
    name: 'OpenAI Model',
    parameters: { model: { __rl: true, mode: 'list', value: 'gpt-5-mini' } },
    credentials: { openAiApi: newCredential('OpenAI') }
  }
});

const conversationMemory = memory({
  type: '@n8n/n8n-nodes-langchain.memoryBufferWindow',
  version: 1.4,
  config: { name: 'Conversation Memory', parameters: { sessionIdType: 'fromInput', contextWindowLength: 10 } }
});

const getQuotationTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Get Quotation',
    parameters: {
      method: 'GET',
      url: expr(
        "{{ $env.FASTAPI_BASE_URL }}/api/v1/quotations/{{ $fromAI('quotation_number', 'The quotation number to look up, e.g. Q-2026-0001', 'string') }}"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [
          {
            name: 'X-Employee-Phone',
            value: expr("{{ $('Employee Chat (test stand-in for WhatsApp)').item.json.sessionId }}")
          }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const generatePdfTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Generate Quotation PDF',
    parameters: {
      method: 'POST',
      url: expr(
        "{{ $env.FASTAPI_BASE_URL }}/api/v1/quotations/{{ $fromAI('quotation_number', 'The quotation number to generate a PDF for, e.g. Q-2026-0001', 'string') }}/pdf"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [
          {
            name: 'X-Employee-Phone',
            value: expr("{{ $('Employee Chat (test stand-in for WhatsApp)').item.json.sessionId }}")
          }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const pdfAgent = node({
  type: '@n8n/n8n-nodes-langchain.agent',
  version: 3.1,
  config: {
    name: 'PDF Assistant',
    parameters: {
      promptType: 'auto',
      options: {
        systemMessage:
          'You are the CNC Shop Copilot PDF assistant. Employees ask you for a printable PDF of a quotation.\n\n' +
          'Ask for the quotation number if the employee has not given one. Call Get Quotation first to confirm it ' +
          'exists -- if not found, tell the employee plainly and ask them to double check the number. ' +
          'Once confirmed, call Generate Quotation PDF and reply with the resulting PDF link. ' +
          'This capability depends on Phase 7 (PDF generation) of the project -- if the Generate Quotation PDF tool ' +
          'errors because the endpoint does not exist yet, tell the employee that PDF generation is not available yet.'
      }
    },
    subnodes: { model: openAiModel, memory: conversationMemory, tools: [getQuotationTool, generatePdfTool] }
  },
  output: [{ output: "Here's your PDF for Q-2026-0100: https://storage.example.com/quotations/Q-2026-0100.pdf" }]
});

const phaseNote = sticky(
  '## Phase 5/7 handoff\n' +
    '- Swap "Employee Chat" for the WhatsApp Trigger node; the AI Agent and tools stay the same.\n' +
    '- X-Employee-Phone currently reuses the chat sessionId as a stand-in -- point it at ' +
    "nodeJson(whatsAppTrigger, 'messages.0.from') once on WhatsApp.\n" +
    '- Generate Quotation PDF calls POST /api/v1/quotations/{quotation_number}/pdf, which does not exist until ' +
    'Phase 7. It is expected to 404 until then -- this is not a bug in this workflow. Once Phase 7 lands, this ' +
    'endpoint should generate the PDF (ReportLab), store it, and return { pdf_url } so this workflow needs no changes.\n' +
    "- Once WhatsApp send is available (Phase 5), consider sending the PDF as a WhatsApp media attachment " +
    "instead of a link, using the WhatsApp Business Cloud node's media-send operation.",
  [chatTrigger, pdfAgent],
  { color: 5 }
);

export default workflow('cnc-generate-pdf', 'CNC Shop Copilot - Generate PDF')
  .add(chatTrigger)
  .to(pdfAgent)
  .add(phaseNote);
