/**
 * CNC Shop Copilot - Assistant
 *
 * n8n workflow ID: 5iPjx5evjjn9bi7J
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/5iPjx5evjjn9bi7J
 *
 * Consolidated replacement for the five separate per-intent workflows
 * (new-quotation.ts, update-material-rate.ts, update-profit-margin.ts,
 * search-job-history.ts, generate-pdf.ts), all now archived. Meta's
 * WhatsApp Cloud API allows only ONE webhook subscription per App, so
 * five workflows each with their own WhatsApp Trigger could never all be
 * active at the same time -- publishing one always stole the webhook
 * from whichever was previously active. This workflow uses a single
 * WhatsApp Trigger and a single AI Agent that covers all four employee
 * capabilities (new quotation, material rate/profit margin update, job
 * history search, quotation PDF) via one combined system prompt and six
 * tools, so exactly one webhook is ever registered.
 *
 * Media handling (image/document uploads for new quotations) is inlined
 * here as a branch off the WhatsApp Trigger: an IF node checks the
 * incoming message type, and if it's an image or document, downloads it
 * via WhatsApp's Media API and re-uploads it to Supabase Storage before
 * building the agent's input; otherwise the agent input is built directly
 * from the message text. Both paths converge on the same agent.
 *
 * Backend URL is hardcoded to https://cnc-shop-copilot.onrender.com in
 * every HTTP Request tool node (n8n Cloud doesn't expose OS environment
 * variables) -- update all of them if the backend is redeployed.
 * Supabase project URL/bucket are likewise hardcoded in Upload to
 * Supabase Storage / Build Agent Input (With File).
 *
 * Credentials (all already created, reused from the previous workflows):
 * - "WhatsApp OAuth account" (whatsAppTriggerApi) -- WhatsApp Trigger
 * - "WhatsApp account" (whatsAppApi) -- Get Media URL, Download Media, Send WhatsApp Reply
 * - "Supabase Storage" (httpBearerAuth) -- Upload to Supabase Storage
 * - "Google Gemini(PaLM) Api account" (googlePalmApi) -- Gemini Model
 * - "Header Auth account" (httpHeaderAuth) -- all six backend tool nodes
 *
 * Known phase-ordering gap: Generate Quotation PDF calls
 * POST /api/v1/quotations/{quotation_number}/pdf, which doesn't exist
 * until Phase 7 -- expected to 404 until then.
 *
 * Fixes applied after live WhatsApp testing:
 * - Meta sends delivery-status webhooks (sent/delivered/read) to the same
 *   URL as incoming messages, but they have no `messages[0]`. Added a
 *   Filter node ("Is Incoming Message?") right after the trigger so only
 *   payloads with an actual incoming message reach the agent.
 * - Gemini model name corrected to `models/gemini-3.1-flash-lite` (the
 *   unsuffixed `models/gemini-3.1-flash` 404s against Google's API).
 * - Supabase Storage's REST API requires both an `Authorization: Bearer`
 *   header (from the httpBearerAuth credential) and a separate `apikey`
 *   header carrying the same secret -- added the latter as a manual
 *   header parameter on Upload to Supabase Storage (left blank below;
 *   fill in with your Supabase secret key directly in n8n, never commit
 *   the real value here).
 */

import { workflow, node, trigger, sticky, newCredential, ifElse, languageModel, memory, tool, fromAi, expr } from '@n8n/workflow-sdk';

const whatsAppTrigger = trigger({
  type: 'n8n-nodes-base.whatsAppTrigger',
  version: 1,
  config: {
    name: 'WhatsApp Trigger',
    parameters: { updates: ['messages'] },
    credentials: { whatsAppTriggerApi: newCredential('WhatsApp OAuth account') }
  },
  output: [{ messages: [{ from: '911234567890', type: 'text', text: { body: 'New quotation for Sharma Industries' } }] }]
});

const isIncomingMessage = node({
  type: 'n8n-nodes-base.filter',
  version: 2.3,
  config: {
    name: 'Is Incoming Message?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' },
        combinator: 'and',
        conditions: [
          { leftValue: expr("{{ $json.messages?.[0]?.from ?? '' }}"), operator: { type: 'string', operation: 'notEmpty' }, rightValue: '' }
        ]
      }
    }
  }
});

const hasMedia = ifElse({
  version: 2.3,
  config: {
    name: 'Has Media?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' },
        combinator: 'or',
        conditions: [
          { leftValue: expr('{{ $json.messages[0].type }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'image' },
          { leftValue: expr('{{ $json.messages[0].type }}'), operator: { type: 'string', operation: 'equals' }, rightValue: 'document' }
        ]
      }
    }
  }
});

const extractMediaId = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Extract Media ID',
    parameters: {
      mode: 'manual',
      assignments: {
        assignments: [
          {
            id: 'media-id',
            name: 'mediaId',
            type: 'string',
            value: expr(
              "{{ $('WhatsApp Trigger').item.json.messages[0].image?.id ?? $('WhatsApp Trigger').item.json.messages[0].document?.id }}"
            )
          },
          {
            id: 'media-filename',
            name: 'mediaFilename',
            type: 'string',
            value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].document?.filename ?? 'upload.jpg' }}")
          }
        ]
      }
    }
  }
});

const getMediaUrl = node({
  type: 'n8n-nodes-base.whatsApp',
  version: 1.1,
  config: {
    name: 'Get Media URL',
    parameters: { resource: 'media', operation: 'mediaUrlGet', mediaGetId: expr("{{ $('Extract Media ID').item.json.mediaId }}") },
    credentials: { whatsAppApi: newCredential('WhatsApp account') }
  }
});

const downloadMedia = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Download Media',
    parameters: {
      method: 'GET',
      url: expr('{{ $json.url }}'),
      authentication: 'predefinedCredentialType',
      nodeCredentialType: 'whatsAppApi',
      options: { response: { response: { responseFormat: 'file', outputPropertyName: 'data' } } }
    },
    credentials: { whatsAppApi: newCredential('WhatsApp account') }
  }
});

const uploadToSupabaseStorage = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Upload to Supabase Storage',
    parameters: {
      method: 'POST',
      // Hardcoded (n8n Cloud has no OS env vars) -- update if the Supabase project changes.
      url: expr(
        "https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/design-uploads/{{ $('Extract Media ID').item.json.mediaId }}-{{ $('Extract Media ID').item.json.mediaFilename }}"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpBearerAuth',
      // Supabase Storage requires this in addition to the Authorization: Bearer
      // header the httpBearerAuth credential adds -- fill in with the same
      // Supabase secret key directly in n8n, never commit the real value here.
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'apikey', value: '' }] },
      sendBody: true,
      contentType: 'binaryData',
      inputDataFieldName: 'data'
    },
    credentials: { httpBearerAuth: newCredential('Supabase Storage') }
  }
});

const buildAgentInputWithFile = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Build Agent Input (With File)',
    parameters: {
      mode: 'manual',
      assignments: {
        assignments: [
          {
            id: 'agent-input',
            name: 'agentInput',
            type: 'string',
            value: expr(
              "{{ $('WhatsApp Trigger').item.json.messages[0].text?.body ?? '' }}\n" +
                "[System note: the employee just uploaded a design file. uploaded_file_url = https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/public/design-uploads/{{ $('Extract Media ID').item.json.mediaId }}-{{ $('Extract Media ID').item.json.mediaFilename }} ]"
            )
          }
        ]
      }
    }
  }
});

const buildAgentInputNoFile = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Build Agent Input (No File)',
    parameters: {
      mode: 'manual',
      assignments: { assignments: [{ id: 'agent-input', name: 'agentInput', type: 'string', value: expr('{{ $json.messages[0].text.body }}') }] }
    }
  }
});

const geminiModel = languageModel({
  type: '@n8n/n8n-nodes-langchain.lmChatGoogleGemini',
  version: 1.1,
  config: {
    name: 'Gemini Model',
    parameters: { modelName: 'models/gemini-3.1-flash-lite' },
    credentials: { googlePalmApi: newCredential('Google Gemini(PaLM) Api account') }
  }
});

const conversationMemory = memory({
  type: '@n8n/n8n-nodes-langchain.memoryBufferWindow',
  version: 1.4,
  config: {
    name: 'Conversation Memory',
    parameters: { sessionIdType: 'customKey', sessionKey: expr("{{ $('WhatsApp Trigger').item.json.messages['0'].from }}"), contextWindowLength: 20 }
  }
});

const createQuotationTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Create Quotation',
    parameters: {
      method: 'POST',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        customer_name: fromAi('customer_name', "The customer's name for this quotation", 'string'),
        laser_charge_method: fromAi(
          'laser_charge_method',
          'Pricing method for laser cutting charges: one of flat_per_design, flat_per_job, per_kg, per_sheet. Ask the employee if unclear.',
          'string'
        ),
        designs: [
          {
            material_name: fromAi('material_name', 'Name of the material, e.g. Mild Steel, Aluminium', 'string'),
            uploaded_file_url: fromAi(
              'uploaded_file_url',
              'URL of the uploaded design file. Usually already present as a system note in the conversation once the employee has sent their file -- extract it from there rather than asking the employee to type a URL.',
              'string'
            ),
            thickness: fromAi('thickness', 'Material thickness in millimetres', 'number'),
            length: fromAi('length', 'Overall length of the design in millimetres', 'number'),
            width: fromAi('width', 'Overall width of the design in millimetres', 'number'),
            quantity: fromAi('quantity', 'Number of pieces to cut', 'number')
          }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const listMaterialsTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'List Materials',
    parameters: {
      method: 'GET',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/materials',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const updateMaterialRateTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Update Material Rate',
    parameters: {
      method: 'PATCH',
      url: expr(
        "https://cnc-shop-copilot.onrender.com/api/v1/materials/{{ $fromAI('material_id', 'Numeric ID of the material to update, resolved via the List Materials tool', 'number') }}/rates"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        purchase_rate: fromAi('purchase_rate', 'New purchase rate per kg -- only include if the employee wants to change it', 'number'),
        selling_rate: fromAi('selling_rate', 'New selling rate per kg -- only include if the employee wants to change it', 'number'),
        profit_margin: fromAi('profit_margin', 'New profit margin percentage -- only include if the employee wants to change it', 'number')
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const searchQuotationsTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Search Quotations',
    parameters: {
      method: 'GET',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }] },
      sendQuery: true,
      specifyQuery: 'keypair',
      queryParameters: {
        parameters: [
          { name: 'customer_name', value: fromAi('customer_name', 'Filter by customer name (partial match) -- omit if not searching by customer', 'string') },
          { name: 'quotation_number', value: fromAi('quotation_number', 'Filter by quotation number (partial match) -- omit if not searching by number', 'string') },
          { name: 'date_from', value: fromAi('date_from', 'Only quotations on or after this date (YYYY-MM-DD) -- omit if not filtering by date', 'string') },
          { name: 'date_to', value: fromAi('date_to', 'Only quotations on or before this date (YYYY-MM-DD) -- omit if not filtering by date', 'string') }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const getQuotationTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Get Quotation',
    parameters: {
      method: 'GET',
      url: expr("https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $fromAI('quotation_number', 'The quotation number to look up, e.g. Q-2026-0001', 'string') }}"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const generateQuotationPdfTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Generate Quotation PDF',
    parameters: {
      method: 'POST',
      url: expr(
        "https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $fromAI('quotation_number', 'The quotation number to generate a PDF for, e.g. Q-2026-0001', 'string') }}/pdf"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const cncAssistant = node({
  type: '@n8n/n8n-nodes-langchain.agent',
  version: 3.1,
  config: {
    name: 'CNC Shop Copilot Assistant',
    parameters: {
      promptType: 'define',
      text: expr('{{ $json.agentInput }}'),
      options: {
        systemMessage:
          'You are the CNC Shop Copilot, an internal WhatsApp assistant for a CNC laser cutting shop. Employees use you for four things: ' +
          'creating quotations, updating material rates/margins, searching quotation history, and getting quotation PDFs. Figure out what ' +
          'the employee wants from their message and follow the matching steps below. Never guess a number, date, name, or dimension -- if ' +
          'information is missing, ask for it.\n\n' +
          '## Creating a new quotation\n' +
          'Collect ALL of the following before calling Create Quotation -- never call it with partial information: Customer name; Material ' +
          'name (e.g. Mild Steel, Aluminium); Thickness in millimetres; Overall length in millimetres; Overall width in millimetres; Quantity ' +
          '(number of pieces); Which laser cutting charge method (flat_per_design, flat_per_job, per_kg, or per_sheet); Their uploaded design ' +
          "file (ask them to send it as a WhatsApp attachment if they haven't -- its URL appears automatically as a system note once sent, " +
          'never ask them to type a URL). Once complete, call Create Quotation exactly once. Reply with the quotation number, estimated ' +
          'weight, and final total. If it errors (unknown material, no laser rate configured), explain plainly and ask how to proceed. Never ' +
          'calculate weight or cost yourself.\n\n' +
          "## Updating a material's rate or profit margin\n" +
          "Ask which material, if not stated. Call List Materials to find it by name and get its numeric id -- if none matches, ask them to " +
          'confirm the exact name. Ask what they want to change (purchase rate, selling rate, and/or profit margin) -- never guess a number. ' +
          'Call Update Material Rate with the resolved id and only the field(s) they want changed. Confirm what changed. Every change is ' +
          'automatically logged by the backend.\n\n' +
          '## Searching quotation history\n' +
          'Ask what they want to search by if unclear (customer name, quotation number, and/or date range). Call Search Quotations with ' +
          'whichever filters they gave -- never invent one. Present results as a short list: quotation number, customer, date, final total. ' +
          'If no matches, say so and ask if they want to try again.\n\n' +
          '## Getting a quotation PDF\n' +
          'Ask for the quotation number if not given. Call Get Quotation first to confirm it exists -- if not found, say so and ask them to ' +
          "double check. Once confirmed, call Generate Quotation PDF and reply with the link. This depends on a later project phase -- if " +
          "that tool errors because the endpoint doesn't exist yet, tell the employee PDF generation isn't available yet.\n\n" +
          'General rules: never perform any calculation yourself (weight, cost, or otherwise) -- always use the tools. Keep replies friendly, ' +
          'concise, and suitable for WhatsApp.'
      }
    },
    subnodes: {
      model: geminiModel,
      memory: conversationMemory,
      tools: [createQuotationTool, listMaterialsTool, updateMaterialRateTool, searchQuotationsTool, getQuotationTool, generateQuotationPdfTool]
    }
  },
  output: [{ output: 'Quotation Q-2026-0100 created for Sharma Industries: estimated weight 12.500 kg, total 1383.13.' }]
});

const sendReply = node({
  type: 'n8n-nodes-base.whatsApp',
  version: 1.1,
  config: {
    name: 'Send WhatsApp Reply',
    parameters: {
      resource: 'message',
      operation: 'send',
      phoneNumberId: '1267017623156387', // CNC CoPilot Meta test number
      recipientPhoneNumber: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
      messageType: 'text',
      textBody: expr('{{ $json.output }}')
    },
    credentials: { whatsAppApi: newCredential('WhatsApp account') }
  },
  output: [{ messages: [{ id: 'wamid.reply123' }] }]
});

const architectureNote = sticky(
  '## Consolidated assistant (single WhatsApp Trigger)\n' +
    "Meta's WhatsApp Cloud API allows only ONE webhook subscription per App -- so this single workflow replaces the " +
    'five separate per-intent workflows from Phase 4/5, each of which had its own WhatsApp Trigger and could not all ' +
    'be active simultaneously on the same Meta App. One AI Agent now covers all four capabilities (new quotation, ' +
    'material rate/margin updates, job history search, quotation PDF) via six tools and one combined system prompt.\n\n' +
    '- Credentials: "WhatsApp OAuth account" (trigger), "WhatsApp account" (send/media), "Supabase Storage", ' +
    '"Google Gemini(PaLM) Api account", "Header Auth account" -- all already created; this workflow reuses them.\n' +
    '- Generate Quotation PDF depends on a Phase 7 backend endpoint that does not exist yet -- expected to 404 until then.',
  [whatsAppTrigger, isIncomingMessage, hasMedia, cncAssistant, sendReply],
  { color: 5 }
);

export default workflow('cnc-shop-copilot-assistant', 'CNC Shop Copilot - Assistant')
  .add(whatsAppTrigger)
  .to(isIncomingMessage)
  .to(
    hasMedia
      .onTrue(extractMediaId.to(getMediaUrl.to(downloadMedia.to(uploadToSupabaseStorage.to(buildAgentInputWithFile.to(cncAssistant))))))
      .onFalse(buildAgentInputNoFile.to(cncAssistant))
  )
  .add(cncAssistant)
  .to(sendReply)
  .add(architectureNote);
