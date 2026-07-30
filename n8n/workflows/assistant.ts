// CNC Shop Copilot - Assistant (formula-only, no AI).
// Replaces the AI-Agent version: every WhatsApp message is now parsed
// deterministically (Parse Command, plain JS, no LLM) into a command +
// fields, routed by Switch to one backend call, formatted by Format Reply.
// See n8n/workflows/README.md for the full command syntax and setup notes.

import {
  workflow,
  node,
  trigger,
  sticky,
  newCredential,
  ifElse,
  switchCase,
  expr,
} from '@n8n/workflow-sdk';

const whatsAppTrigger = trigger({
  type: 'n8n-nodes-base.whatsAppTrigger',
  version: 1,
  config: {
    name: 'WhatsApp Trigger',
    parameters: { updates: ['messages'] },
    credentials: { whatsAppTriggerApi: newCredential('WhatsApp OAuth account') }
  },
  output: [{ messages: [{ from: '911234567890', type: 'text', text: { body: 'DASHBOARD' } }] }]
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

// Parses the incoming message (text.body, or the image/document caption if
// media is attached) into { command, args, parseError }. No AI -- plain
// keyword matching + "Label: value" line parsing. See README.md for the
// full command syntax this implements.
const parseCommand = node({
  type: 'n8n-nodes-base.code',
  version: 2,
  config: {
    name: 'Parse Command',
    parameters: {
      mode: 'runOnceForEachItem',
      language: 'javaScript',
      jsCode: `
const message = $json.messages[0];
const hasMedia = !!(message.image || message.document);
const rawText = hasMedia
  ? (message.image?.caption ?? message.document?.caption ?? '')
  : (message.text?.body ?? '');

const lines = rawText.split('\\n').map(l => l.trim()).filter(l => l.length > 0);
if (lines.length === 0) {
  return {
    command: 'unknown',
    args: {},
    parseError: "I couldn't find a command in that message. Try NEW QUOTATION, SEARCH, or DASHBOARD.",
  };
}

const firstLine = lines[0];
const firstLineUpper = firstLine.toUpperCase();

function trailingToken(line, keywordLength) {
  const rest = line.slice(keywordLength).trim();
  return rest.length > 0 ? rest.split(/\\s+/)[0] : null;
}

let command = null;
let inlineArg = null;
let field = null;

if (firstLineUpper.startsWith('NEW QUOTATION')) {
  command = 'new_quotation';
} else if (firstLineUpper.startsWith('ATTACH')) {
  command = 'attach';
  inlineArg = trailingToken(firstLine, 6);
} else if (firstLineUpper.startsWith('UPDATE RATE')) {
  command = 'update_rate';
} else if (firstLineUpper.startsWith('SEARCH')) {
  command = 'search';
} else if (firstLineUpper.startsWith('GET PDF')) {
  command = 'get_quotation_field';
  field = 'pdf';
  inlineArg = trailingToken(firstLine, 7);
} else if (firstLineUpper.startsWith('GET DXF')) {
  command = 'get_quotation_field';
  field = 'dxf';
  inlineArg = trailingToken(firstLine, 7);
} else if (firstLineUpper.startsWith('GET IMAGE')) {
  command = 'get_quotation_field';
  field = 'image';
  inlineArg = trailingToken(firstLine, 9);
} else if (firstLineUpper.startsWith('EDIT')) {
  command = 'edit';
  inlineArg = trailingToken(firstLine, 4);
} else if (firstLineUpper.startsWith('DUPLICATE')) {
  command = 'duplicate';
  inlineArg = trailingToken(firstLine, 9);
} else if (firstLineUpper.startsWith('DASHBOARD')) {
  command = 'dashboard';
} else {
  return {
    command: 'unknown',
    args: {},
    parseError:
      "I didn't recognize that command. Try: NEW QUOTATION, ATTACH <number>, UPDATE RATE, SEARCH, " +
      "GET PDF/DXF/IMAGE <number>, EDIT <number>, DUPLICATE <number>, or DASHBOARD.",
  };
}

const fields = {};
for (const line of lines.slice(1)) {
  const sep = line.indexOf(':');
  if (sep === -1) continue;
  const label = line.slice(0, sep).trim().toLowerCase().replace(/[^a-z0-9%]+/g, ' ').trim();
  const value = line.slice(sep + 1).trim();
  if (value.length > 0) fields[label] = value;
}

function pick(aliases) {
  for (const alias of aliases) {
    if (fields[alias] !== undefined) return fields[alias];
  }
  return null;
}

const errors = [];

function parseNumber(value, label) {
  if (value === null) return null;
  const cleaned = value.replace(/[^0-9.\\-]/g, '');
  const num = parseFloat(cleaned);
  if (Number.isNaN(num)) {
    errors.push(\`"\${label}" must be a number (got "\${value}").\`);
    return null;
  }
  return num;
}

function parseDateField(value, label) {
  if (value === null) return null;
  const match = value.match(/^(\\d{1,2})-(\\d{1,2})-(\\d{4})$/);
  if (!match) {
    errors.push(\`"\${label}" must be in DD-MM-YYYY format (got "\${value}").\`);
    return null;
  }
  const [, day, month, year] = match;
  return \`\${year}-\${month.padStart(2, '0')}-\${day.padStart(2, '0')}\`;
}

const customerName = pick(['customer', 'customer name']);
const customerPhone = pick(['phone', 'customer phone', 'phone number']);
const materialName = pick(['material']);
const thickness = pick(['thickness']);
const netWeight = pick(['net weight', 'weight']);
const wastePercent = pick(['waste%', 'waste %', 'waste']);
const rate = pick(['rate']);
const margin = pick(['margin', 'profit margin']);
const laserCharges = pick(['laser charges', 'laser']);
const otherCharges = pick(['other charges', 'other']);
const quantity = pick(['quantity', 'qty']);
const remarks = pick(['remarks', 'remark']);
const dateFrom = pick(['date from', 'from']);
const dateTo = pick(['date to', 'to']);
const quotationNumberField = pick(['quotation', 'quotation number']);

const args = { quotationNumber: inlineArg };

if (command === 'new_quotation') {
  if (!customerName) errors.push('Customer name is required (e.g. "Customer: ABC Ltd").');
  if (!materialName) errors.push('Material name is required (e.g. "Material: Mild Steel").');
  if (thickness === null) errors.push('Thickness is required (e.g. "Thickness: 5").');
  if (netWeight === null) errors.push('Net Weight is required (e.g. "Net Weight: 12.5").');
  if (wastePercent === null) errors.push('Waste% is required (e.g. "Waste%: 10").');
  if (laserCharges === null) errors.push('Laser Charges is required (e.g. "Laser Charges: 500").');

  args.customer_name = customerName;
  args.customer_phone = customerPhone;
  args.material_name = materialName;
  args.thickness = parseNumber(thickness, 'Thickness');
  args.net_weight = parseNumber(netWeight, 'Net Weight');
  args.waste_percent = parseNumber(wastePercent, 'Waste%');
  args.rate = parseNumber(rate, 'Rate');
  args.margin = parseNumber(margin, 'Margin');
  args.laser_charges = parseNumber(laserCharges, 'Laser Charges') ?? 0;
  args.other_charges = parseNumber(otherCharges, 'Other Charges') ?? 0;
  args.quantity = parseNumber(quantity, 'Quantity');
  args.remarks = remarks;
} else if (command === 'attach') {
  if (!hasMedia) errors.push('Please attach the design file (image or document) with this command as its caption.');
  if (!inlineArg) errors.push('Please include the quotation number, e.g. "ATTACH Q0007".');
  args.mediaType = message.image ? 'image' : (message.document ? 'document' : null);
  args.mediaId = message.image?.id ?? message.document?.id ?? null;
} else if (command === 'update_rate') {
  if (!materialName) errors.push('Material name is required (e.g. "Material: Mild Steel").');
  if (rate === null && margin === null) errors.push('Provide at least a new Rate or Margin to update.');
  args.material_name = materialName;
  args.rate = parseNumber(rate, 'Rate');
  args.margin = parseNumber(margin, 'Margin');
} else if (command === 'search') {
  args.customer_name = customerName;
  args.customer_phone = customerPhone;
  args.quotation_number = quotationNumberField;
  args.material_name = materialName;
  args.date_from = parseDateField(dateFrom, 'Date From');
  args.date_to = parseDateField(dateTo, 'Date To');
} else if (command === 'get_quotation_field') {
  args.field = field;
  if (!inlineArg) errors.push(\`Please include the quotation number, e.g. "GET \${field.toUpperCase()} Q0007".\`);
} else if (command === 'edit') {
  if (!inlineArg) errors.push('Please include the quotation number, e.g. "EDIT Q0007".');
  args.customer_name = customerName;
  args.customer_phone = customerPhone;
  args.material_name = materialName;
  args.thickness = parseNumber(thickness, 'Thickness');
  args.net_weight = parseNumber(netWeight, 'Net Weight');
  args.waste_percent = parseNumber(wastePercent, 'Waste%');
  args.rate = parseNumber(rate, 'Rate');
  args.margin = parseNumber(margin, 'Margin');
  args.laser_charges = parseNumber(laserCharges, 'Laser Charges');
  args.other_charges = parseNumber(otherCharges, 'Other Charges');
  args.quantity = parseNumber(quantity, 'Quantity');
  args.remarks = remarks;
} else if (command === 'duplicate') {
  if (!inlineArg) errors.push('Please include the quotation number, e.g. "DUPLICATE Q0007".');
}

return { command, args, parseError: errors.length > 0 ? errors.join(' ') : null };
`.trim()
    }
  }
});

const hasParseError = ifElse({
  version: 2.3,
  config: {
    name: 'Has Parse Error?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr('{{ $json.parseError }}'), operator: { type: 'string', operation: 'exists' }, rightValue: '' }
        ]
      }
    }
  }
});

const formatErrorReply = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Format Error Reply',
    parameters: {
      mode: 'manual',
      assignments: { assignments: [{ id: 'error-output', name: 'output', type: 'string', value: expr('{{ $json.parseError }}') }] }
    }
  }
});

const routeByCommand = switchCase({
  version: 3.4,
  config: {
    name: 'Route by Command',
    parameters: {
      rules: {
        values: [
          { outputKey: 'new_quotation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'new_quotation' }] } },
          { outputKey: 'attach', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'attach' }] } },
          { outputKey: 'update_rate', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'update_rate' }] } },
          { outputKey: 'search', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'search' }] } },
          { outputKey: 'get_quotation_field', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'get_quotation_field' }] } },
          { outputKey: 'edit', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'edit' }] } },
          { outputKey: 'duplicate', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'duplicate' }] } },
          { outputKey: 'dashboard', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'dashboard' }] } }
        ]
      },
      options: { fallbackOutput: 'extra', renameFallbackOutput: 'Unknown' }
    }
  }
});

const HEADER_PHONE = { name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") };

const createQuotation = node({
  type: 'n8n-nodes-base.httpRequest',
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
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        customer_name: expr("{{ $('Parse Command').item.json.args.customer_name }}"),
        customer_phone: expr("{{ $('Parse Command').item.json.args.customer_phone }}"),
        material_name: expr("{{ $('Parse Command').item.json.args.material_name }}"),
        thickness: expr("{{ $('Parse Command').item.json.args.thickness }}"),
        net_weight: expr("{{ $('Parse Command').item.json.args.net_weight }}"),
        waste_percent: expr("{{ $('Parse Command').item.json.args.waste_percent }}"),
        rate: expr("{{ $('Parse Command').item.json.args.rate }}"),
        margin: expr("{{ $('Parse Command').item.json.args.margin }}"),
        laser_charges: expr("{{ $('Parse Command').item.json.args.laser_charges }}"),
        other_charges: expr("{{ $('Parse Command').item.json.args.other_charges }}"),
        quantity: expr("{{ $('Parse Command').item.json.args.quantity }}"),
        remarks: expr("{{ $('Parse Command').item.json.args.remarks }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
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
          { id: 'media-id', name: 'mediaId', type: 'string', value: expr("{{ $('Parse Command').item.json.args.mediaId }}") },
          { id: 'quotation-number', name: 'quotationNumber', type: 'string', value: expr("{{ $('Parse Command').item.json.args.quotationNumber }}") },
          { id: 'media-filename', name: 'mediaFilename', type: 'string', value: expr("{{ $('Parse Command').item.json.args.mediaType === 'image' ? 'image.jpg' : 'design.dxf' }}") }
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
      // New "quotations" bucket (folder-per-quotation), separate from the old flat "design-uploads" bucket.
      url: expr(
        "https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/quotations/Quotations/{{ $('Extract Media ID').item.json.quotationNumber }}/{{ $('Extract Media ID').item.json.mediaFilename }}"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpBearerAuth',
      // Supabase Storage requires this in addition to the Authorization: Bearer
      // header the credential adds -- paste the same Supabase secret key into
      // this field directly in n8n (never commit the real value here).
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

const attachFiles = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Attach Files',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Extract Media ID').item.json.quotationNumber }}/files"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        design_file_url: expr(
          "{{ $('Parse Command').item.json.args.mediaType === 'document' ? 'https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/public/quotations/Quotations/' + $('Extract Media ID').item.json.quotationNumber + '/' + $('Extract Media ID').item.json.mediaFilename : null }}"
        ),
        image_url: expr(
          "{{ $('Parse Command').item.json.args.mediaType === 'image' ? 'https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/public/quotations/Quotations/' + $('Extract Media ID').item.json.quotationNumber + '/' + $('Extract Media ID').item.json.mediaFilename : null }}"
        )
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const updateMaterialRateByName = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Update Material Rate By Name',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/materials/by-name/{{ $('Parse Command').item.json.args.material_name }}/rates"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        selling_rate: expr("{{ $('Parse Command').item.json.args.rate }}"),
        profit_margin: expr("{{ $('Parse Command').item.json.args.margin }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const searchQuotations = node({
  type: 'n8n-nodes-base.httpRequest',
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
      headerParameters: { parameters: [HEADER_PHONE] },
      sendQuery: true,
      specifyQuery: 'keypair',
      queryParameters: {
        parameters: [
          { name: 'customer_name', value: expr("{{ $('Parse Command').item.json.args.customer_name }}") },
          { name: 'customer_phone', value: expr("{{ $('Parse Command').item.json.args.customer_phone }}") },
          { name: 'quotation_number', value: expr("{{ $('Parse Command').item.json.args.quotation_number }}") },
          { name: 'material_name', value: expr("{{ $('Parse Command').item.json.args.material_name }}") },
          { name: 'date_from', value: expr("{{ $('Parse Command').item.json.args.date_from }}") },
          { name: 'date_to', value: expr("{{ $('Parse Command').item.json.args.date_to }}") }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

// Search Quotations returns a JSON array, which n8n's HTTP Request node
// splits into one item per element -- Aggregate collapses it back into a
// single { results: [...] } item so Format Reply builds one WhatsApp
// message instead of firing once per matching quotation.
const aggregateSearchResults = node({
  type: 'n8n-nodes-base.aggregate',
  version: 1,
  config: {
    name: 'Aggregate Search Results',
    parameters: { aggregate: 'aggregateAllItemData', destinationFieldName: 'results' }
  }
});

const getQuotationForField = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Get Quotation',
    parameters: {
      method: 'GET',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const needsPdfGeneration = ifElse({
  version: 2.3,
  config: {
    name: 'Needs PDF Generation?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr("{{ $('Parse Command').item.json.args.field }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'pdf' },
          { leftValue: expr('{{ $json.pdf_url }}'), operator: { type: 'string', operation: 'empty' }, rightValue: '' }
        ]
      }
    }
  }
});

const generateQuotationPdf = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Generate Quotation PDF',
    parameters: {
      method: 'POST',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/pdf"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const editQuotation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Edit Quotation',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        customer_name: expr("{{ $('Parse Command').item.json.args.customer_name }}"),
        customer_phone: expr("{{ $('Parse Command').item.json.args.customer_phone }}"),
        material_name: expr("{{ $('Parse Command').item.json.args.material_name }}"),
        thickness: expr("{{ $('Parse Command').item.json.args.thickness }}"),
        net_weight: expr("{{ $('Parse Command').item.json.args.net_weight }}"),
        waste_percent: expr("{{ $('Parse Command').item.json.args.waste_percent }}"),
        rate: expr("{{ $('Parse Command').item.json.args.rate }}"),
        margin: expr("{{ $('Parse Command').item.json.args.margin }}"),
        laser_charges: expr("{{ $('Parse Command').item.json.args.laser_charges }}"),
        other_charges: expr("{{ $('Parse Command').item.json.args.other_charges }}"),
        quantity: expr("{{ $('Parse Command').item.json.args.quantity }}"),
        remarks: expr("{{ $('Parse Command').item.json.args.remarks }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const duplicateQuotation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Duplicate Quotation',
    parameters: {
      method: 'POST',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/duplicate"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const getDashboard = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Get Dashboard',
    parameters: {
      method: 'GET',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/admin/reports/dashboard',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const formatUnknownReply = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Format Unknown Reply',
    parameters: {
      mode: 'manual',
      assignments: { assignments: [{ id: 'unknown-output', name: 'output', type: 'string', value: expr('{{ $json.parseError }}') }] }
    }
  }
});

// Shared by every successful command branch -- reads the command/args from
// Parse Command and the backend response from whichever node ran last, and
// builds the one WhatsApp reply text. No AI -- plain template strings.
const formatReply = node({
  type: 'n8n-nodes-base.code',
  version: 2,
  config: {
    name: 'Format Reply',
    parameters: {
      mode: 'runOnceForEachItem',
      language: 'javaScript',
      jsCode: `
const command = $('Parse Command').item.json.command;
const args = $('Parse Command').item.json.args;
const result = $json;

function money(value) {
  return value === null || value === undefined ? '-' : Number(value).toFixed(2);
}

let output;

if (command === 'new_quotation') {
  output = \`Quotation created!\\nNumber: \${result.quotation_number}\\nEffective Weight: \${result.effective_weight} kg\\n\` +
    \`Material Cost: \${money(result.material_cost)}\\nSubtotal: \${money(result.subtotal)}\\nProfit: \${money(result.profit_amount)}\\n\` +
    \`Grand Total: \${money(result.final_total)}\\n\\nIf you have a design file, send it now with "ATTACH \${result.quotation_number}" as its caption.\`;
} else if (command === 'attach') {
  output = \`Got it -- file attached to \${args.quotationNumber}.\`;
} else if (command === 'update_rate') {
  output = \`Updated \${result.name}: rate is now \${money(result.selling_rate)}, margin \${money(result.profit_margin)}%.\`;
} else if (command === 'search') {
  const list = result.results || [];
  output = list.length === 0
    ? 'No matching quotations found.'
    : \`Found \${list.length} quotation(s):\\n\` + list.map(q =>
        \`\${q.quotation_number} - \${q.customer_name} - \${(q.created_at || '').slice(0, 10)} - \${money(q.final_total)}\`
      ).join('\\n');
} else if (command === 'get_quotation_field') {
  if (args.field === 'pdf') {
    output = result.pdf_url ? \`PDF: \${result.pdf_url}\` : 'No PDF available yet.';
  } else if (args.field === 'dxf') {
    output = result.design_file_url ? \`Design file: \${result.design_file_url}\` : 'No design file attached yet.';
  } else {
    output = result.image_url ? \`Image: \${result.image_url}\` : 'No image attached yet.';
  }
} else if (command === 'edit') {
  output = \`Updated \${result.quotation_number}. New grand total: \${money(result.final_total)}.\`;
} else if (command === 'duplicate') {
  output = \`Duplicated as \${result.quotation_number}. Grand total: \${money(result.final_total)}.\`;
} else if (command === 'dashboard') {
  const recent = (result.recent_quotations || []).map(q =>
    \`\${q.quotation_number} - \${q.customer_name} - \${money(q.final_total)}\`
  ).join('\\n');
  output = \`Total quotations: \${result.total_quotations}\\nToday: \${result.today_quotations}\\n\` +
    \`This month's revenue: \${money(result.monthly_revenue)}\\nMost used material: \${result.most_used_material || 'N/A'}\\n\\nRecent:\\n\${recent}\`;
} else {
  output = 'Done.';
}

return { output };
`.trim()
    }
  }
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
  '## Formula-only assistant (no AI, single WhatsApp Trigger)\n' +
    'Employees send one message per action: first line is a command keyword ' +
    '(NEW QUOTATION, ATTACH, UPDATE RATE, SEARCH, GET PDF/DXF/IMAGE, EDIT, DUPLICATE, DASHBOARD), ' +
    'remaining lines are "Label: value" pairs. "Parse Command" (a plain Code node, no LLM) extracts ' +
    'the command + fields; "Route by Command" (Switch) sends it to exactly one backend HTTP call; ' +
    '"Format Reply" (another plain Code node) builds the WhatsApp reply text. All arithmetic happens ' +
    'in FastAPI, never here -- this workflow does zero calculation of its own.\n\n' +
    '- File attachment is always two-step: NEW QUOTATION returns a quotation_number; a later ATTACH ' +
    '<number> message (design file as its caption) uploads to the new "quotations" Supabase Storage ' +
    'bucket, folder-per-quotation.\n' +
    '- Credentials: "WhatsApp OAuth account" (trigger), "WhatsApp account" (send/media), ' +
    '"Supabase Storage" (+ manual apikey header), "Header Auth account" (all backend calls). ' +
    'No Gemini/LLM credential needed anymore.',
  [whatsAppTrigger, isIncomingMessage, parseCommand, routeByCommand, sendReply],
  { color: 5 }
);

export default workflow('cnc-shop-copilot-assistant', 'CNC Shop Copilot - Assistant')
  .add(whatsAppTrigger)
  .to(isIncomingMessage)
  .to(parseCommand)
  .to(
    hasParseError
      .onTrue(formatErrorReply.to(sendReply))
      .onFalse(
        routeByCommand
          .onCase(0, createQuotation.to(formatReply))
          .onCase(1, extractMediaId.to(getMediaUrl.to(downloadMedia.to(uploadToSupabaseStorage.to(attachFiles.to(formatReply))))))
          .onCase(2, updateMaterialRateByName.to(formatReply))
          .onCase(3, searchQuotations.to(aggregateSearchResults.to(formatReply)))
          .onCase(4, getQuotationForField.to(needsPdfGeneration.onTrue(generateQuotationPdf.to(formatReply)).onFalse(formatReply)))
          .onCase(5, editQuotation.to(formatReply))
          .onCase(6, duplicateQuotation.to(formatReply))
          .onCase(7, getDashboard.to(formatReply))
          .onCase(8, formatUnknownReply.to(sendReply))
      )
  )
  .add(formatReply)
  .to(sendReply)
  .add(architectureNote);
