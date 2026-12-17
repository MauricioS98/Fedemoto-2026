/**
 * Extractor maestro de conciliación entre el extracto CSV de ePayco y la BD en la nube (fcm_db).
 * Cruza las 1.768 transacciones del CSV contra payments, license_payments,
 * event_registration_payments y public_event_registration_intents.
 *
 * Genera: datos_conciliacion_epayco_2026.json
 */
const fs = require('fs');
const path = require('path');

const BACKEND_DIR = 'C:\\Users\\USER\\Desktop\\MINERVA SMS\\backend\\Sistema-administrativo-deportivo-FEDEMOTO-Back';
const mysql = require(path.join(BACKEND_DIR, 'node_modules', 'mysql2/promise'));
const CSV_PATH = 'C:\\Users\\USER\\Downloads\\transacciones_13-12-2026, 12_48_39.csv';
const OUTPUT_JSON = path.join(__dirname, 'datos_conciliacion_epayco_2026.json');

const CONFIRMED_MANUAL_MIRROR_LICENSE_IDS = new Set([
  'PAY1778776202049', // Juan David Camacho Saavedra ($231.400 Transferencia efecty-9390 vs PAY1778702147975 ePayco Aceptada/REJECTED)
  'PAY1778723371322', // Bryan Morales Garcia ($60.000 Transferencia ref "366385956" = epayco_ref de PAY1778702163706)
]);

const SAME_DAY_LICENSE_ALERT_PAIRS = [
  { ep_id: 'PAY1769481124710', man_id: 'PAY1769481565379', pilot: 'Miguel Angel LOPEZ MARTINEZ', league: 'Quindío', val: 78600, note: 'Misma fecha 26/01/2026: Epayco $78.600 (3 mod.) + PSE $78.600 (1 mod., ref 114)' },
  { ep_id: 'PAY1778264637671', man_id: 'PAY1778265027404', pilot: 'DANIEL SEBASTIAN ANGARITA BADILLO', league: 'Santander', val: 231400, note: 'Misma fecha 08/05/2026: Epayco $231.400 + Otro $231.400 (ref 800176937)' },
  { ep_id: 'PAY1778600651265', man_id: 'PAY1778940708469', pilot: 'GIOVANNY ANDRES GARZON OSORIO', league: 'Tolima', val: 231400, note: '12/05 Epayco $231.400 + 16/05 Otro $231.400 (ref "Convenio")' },
  { ep_id: 'PAY1787970217338', man_id: 'PAY1787971663573', pilot: 'Cristopher Méndez Perdomo', league: 'Huila', val: 60000, note: 'Misma fecha 28/08/2026: Epayco $60.000 Por Evento + Transf. $60.000' },
];

function loadEnv(envPath) {
  const envContent = fs.readFileSync(envPath, 'utf8');
  const env = {};
  for (const line of envContent.split(/\r?\n/)) {
    const m = line.match(/^([^#=]+)=(.*)$/);
    if (m) env[m[1].trim()] = m[2].trim().replace(/^["']|["']$/g, '');
  }
  return env;
}

function parseSemicolonCSV(filePath) {
  const raw = fs.readFileSync(filePath, 'utf8');
  const lines = raw.split(/\r?\n/).filter((l) => l.trim().length > 0);
  const headers = lines[0].replace(/^\uFEFF/, '').split(';').map((h) => h.trim());
  return lines.slice(1).map((line) => {
    const cols = line.split(';');
    const obj = {};
    headers.forEach((h, i) => {
      obj[h] = (cols[i] || '').trim();
    });
    return obj;
  });
}

function csvDateToIso(dateStr) {
  // "03-12-2026 23:33:33" -> "2026-12-03T23:33:33-05:00"
  const m = String(dateStr || '').match(/^(\d{2})-(\d{2})-(\d{4})\s+(\d{2}):(\d{2}):(\d{2})$/);
  if (!m) return null;
  return `${m[3]}-${m[2]}-${m[1]}T${m[4]}:${m[5]}:${m[6]}-05:00`;
}

async function main() {
  const csvRows = parseSemicolonCSV(CSV_PATH);
  const env = loadEnv(path.join(BACKEND_DIR, '.env'));
  const conn = await mysql.createConnection({
    host: env.DB_HOST,
    port: Number(env.DB_PORT),
    user: env.DB_USER,
    password: env.DB_PASSWORD,
    database: env.DB_NAME,
    ssl: { rejectUnauthorized: false },
  });

  try {
    // 1. Todos los pagos en BD
    const [dbPays] = await conn.query(`
      SELECT
        p.id_payment, p.state, p.value, p.date, p.create_date,
        p.reference, p.payment_reference, p.epayco_ref, p.epayco_transaction_id,
        mp.name AS mean_name,
        (SELECT COUNT(*) FROM license_payments lp WHERE lp.id_payment = p.id_payment) AS lic_cnt,
        (SELECT COUNT(*) FROM event_registration_payments erp WHERE erp.id_payment = p.id_payment) AS ev_cnt,
        (SELECT COUNT(*) FROM sport_right_payments srp WHERE srp.id_payment = p.id_payment) AS sr_cnt
      FROM payments p
      LEFT JOIN mean_payments mp ON mp.id_mean_payment = p.id_mean_payment
    `);

    // 2. Detalles completos de licencias y eventos por id_payment
    const [licInfoRows] = await conn.query(`
      SELECT
        lp.id_payment, l.id_license, l.type AS license_type, l.policy_type, l.license_number,
        l.value AS license_value, m.name AS modality_name,
        pi.id_pilot, pi.document_identification, pi.name AS pilot_name,
        c.name AS club_name, lg.department AS league_name,
        mc.card_paid
      FROM license_payments lp
      LEFT JOIN licenses l ON l.id_license = lp.id_license
      LEFT JOIN modalities m ON m.id_modality = l.id_modality
      LEFT JOIN pilot_licence pl ON pl.id_license = l.id_license
      LEFT JOIN pilots pi ON pi.id_pilot = pl.id_pilot
      LEFT JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN leagues lg ON lg.id_league = c.id_league
      LEFT JOIN (SELECT id_pilot, MAX(is_paid) AS card_paid FROM membership_card GROUP BY id_pilot) mc ON mc.id_pilot = pi.id_pilot
    `);
    const licByPay = new Map();
    for (const r of licInfoRows) {
      if (!licByPay.has(r.id_payment)) licByPay.set(r.id_payment, []);
      licByPay.get(r.id_payment).push(r);
    }

    const [evInfoRows] = await conn.query(`
      SELECT
        erp.id_payment, er.id_event_registration, TRIM(er.id_event) AS id_event,
        ev.name AS event_name, ev.date AS event_date, m.name AS modality_name,
        er.value AS er_value, er.is_manual, er.state AS er_state,
        pi.id_pilot, pi.document_identification, pi.name AS pilot_name,
        c.name AS club_name, lg.department AS league_name
      FROM event_registration_payments erp
      INNER JOIN event_registrations er ON er.id_event_registration = erp.id_event_registration
      INNER JOIN events ev ON ev.id_event = er.id_event
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      LEFT JOIN pilots pi ON pi.id_pilot = er.id_pilot
      LEFT JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN leagues lg ON lg.id_league = c.id_league
    `);
    const evByPay = new Map();
    for (const r of evInfoRows) {
      if (!evByPay.has(r.id_payment)) evByPay.set(r.id_payment, []);
      evByPay.get(r.id_payment).push(r);
    }

    // 3. Intents de inscripciones públicas + categorías del piloto en el evento
    const [intentRows] = await conn.query(`
      SELECT
        peri.*, TRIM(peri.id_event) AS clean_event_id,
        ev.name AS event_name, ev.date AS event_date, m.name AS modality_name,
        pi.document_identification, pi.name AS pilot_name,
        c.name AS club_name, lg.department AS league_name
      FROM public_event_registration_intents peri
      LEFT JOIN events ev ON ev.id_event = peri.id_event
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      LEFT JOIN pilots pi ON pi.id_pilot = peri.id_pilot
      LEFT JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN leagues lg ON lg.id_league = c.id_league
    `);
    const intentByPay = new Map(intentRows.map((r) => [r.id_payment, r]));

    // Todas las event_registrations (con sus pagos APPROVED asociados) indexadas por pilot+event
    const [allRegPayRows] = await conn.query(`
      SELECT
        er.id_event_registration, TRIM(er.id_event) AS id_event, er.id_pilot, er.value AS er_value, er.is_manual, er.state AS er_state,
        p.id_payment, mp.name AS mean_name, p.value AS pay_value, p.date AS pay_date, p.payment_reference
      FROM event_registrations er
      LEFT JOIN event_registration_payments erp ON erp.id_event_registration = er.id_event_registration
      LEFT JOIN payments p ON p.id_payment = erp.id_payment AND p.state = 'APPROVED'
      LEFT JOIN mean_payments mp ON mp.id_mean_payment = p.id_mean_payment
    `);
    const regsByPilotEv = new Map();
    for (const r of allRegPayRows) {
      const k = `${r.id_pilot}::${r.id_event}`;
      if (!regsByPilotEv.has(k)) regsByPilotEv.set(k, []);
      regsByPilotEv.get(k).push(r);
    }

    // Index DB payments
    const byEpaycoRef = new Map();
    const byPayRef = new Map();
    const byTxId = new Map();
    const addIdx = (map, k, val) => {
      const s = String(k || '').trim();
      if (!s) return;
      if (!map.has(s)) map.set(s, []);
      map.get(s).push(val);
    };
    for (const p of dbPays) {
      addIdx(byEpaycoRef, p.epayco_ref, p);
      addIdx(byPayRef, p.payment_reference, p);
      addIdx(byTxId, p.epayco_transaction_id, p);
    }

    const csvRecords = [];
    const mismatchedLicenses = [];
    const unlinkedIntents = [];
    const manualMirrorMap = new Map(); // man_id -> { man_val, man_mean, man_ref, epayco_payments: [], total_regs_in_man_batch }

    for (const r of csvRows) {
      const refPayco = r['Ref.Payco'];
      const refCli = r['RefCliente'];
      const refCliPrefix = refCli.split('-')[0].trim();
      const recibo = r['Recibo'];
      const gross = Number(r['Valor'] || 0);
      const net = Number(r['Dinero Abonado (COP)'] || 0);
      const fee = Math.round((gross - net) * 100) / 100;
      const desc = r['Descripción Producto'] || '';

      let candidates = byEpaycoRef.get(refPayco) || byPayRef.get(refCliPrefix) || byPayRef.get(refCli) || byTxId.get(recibo) || [];
      candidates.sort((a, b) => {
        const sc = (x) => (x.state === 'APPROVED' ? 10 : 0) + (x.mean_name === 'Epayco' ? 5 : 0);
        return sc(b) - sc(a);
      });
      const dbp = candidates[0] || null;

      let productGroup = 'Otro';
      if (desc.startsWith('Licencia Nacional') || desc.startsWith('Licencia por Evento')) {
        productGroup = desc.startsWith('Licencia Nacional') ? 'Licencia Nacional' : 'Licencia por Evento';
      } else if (desc.includes('Gran premio Vitrix')) {
        productGroup = 'Gran premio Vitrix';
      } else if (desc.includes('Gran premio BMW Motorrad')) {
        productGroup = 'Gran premio BMW Motorrad';
      } else if (desc.includes('GRAN PREMIO IRC')) {
        productGroup = 'GRAN PREMIO IRC';
      } else if (desc.includes('Enduro FIM 2026')) {
        productGroup = 'Enduro FIM 2026';
      }

      let statusCategory = 'CONCILIADO_LINKED';
      let subCategory = 'Enlazado en BD';

      if (!dbp) {
        statusCategory = 'SOLO_CSV';
        subCategory = 'No existe en payments';
      } else if (dbp.id_payment === 'PAY1768870997915' || (evByPay.get(dbp.id_payment) || []).some((e) => e.id_event === 'EVENT1777572859679')) {
        statusCategory = 'PRUEBA_SISTEMA';
        subCategory = dbp.id_payment === 'PAY1768870997915' ? 'Prueba inicial Licencia ($10.050)' : 'Evento Prueba ($10.000)';
        if (dbp.id_payment === 'PAY1768870997915') productGroup = 'Prueba Sistema';
        else productGroup = 'Prueba Sistema';
      } else if (dbp.state !== 'APPROVED') {
        statusCategory = 'LICENCIA_DESFASADA_BD';
        subCategory = `BD en estado ${dbp.state}`;
        const lics = licByPay.get(dbp.id_payment) || [];
        const l0 = lics[0] || {};
        mismatchedLicenses.push({
          id_payment: dbp.id_payment,
          epayco_ref: refPayco,
          ref_cliente: refCli,
          date: csvDateToIso(r['Fecha']),
          gross,
          net,
          fee,
          franchise: r['Franquicia'],
          bank: r['Banco'],
          db_state: dbp.state,
          pilot_id: l0.id_pilot || null,
          pilot_name: (l0.pilot_name || desc.replace(/^Licencia [^ ]+\s*-\s*/, '')).trim(),
          document_identification: l0.document_identification || r['Documento'] || '',
          club_name: l0.club_name || '',
          league_name: l0.league_name || 'Sin Liga',
          license_type: l0.license_type || (desc.startsWith('Licencia Nacional') ? 'NACIONAL' : 'POR_EVENTO'),
          policy_type: l0.policy_type || 'A',
          license_number: l0.license_number || '',
          license_value: Number(l0.license_value || gross),
          card_paid: Boolean(l0.card_paid),
          licenses: lics.map((x) => ({
            id_license: x.id_license,
            modality: x.modality_name || 'Sin modalidad',
            license_number: x.license_number || '',
            type: x.license_type || 'NACIONAL',
            license_value: Number(x.license_value || 0),
            policy_type: x.policy_type || null,
          })),
          has_manual_mirror: dbp.id_payment === 'PAY1778702147975',
          manual_mirror_id: dbp.id_payment === 'PAY1778702147975' ? 'PAY1778776202049' : null,
        });
      } else if (dbp.lic_cnt === 0 && dbp.ev_cnt === 0 && dbp.sr_cnt === 0) {
        const it = intentByPay.get(dbp.id_payment);
        const k = it ? `${it.id_pilot}::${it.clean_event_id}` : null;
        const pilotEvRegs = k ? (regsByPilotEv.get(k) || []) : [];

        const manualLinks = pilotEvRegs.filter((x) => x.id_payment && x.mean_name !== 'Epayco');
        const epaycoLinks = pilotEvRegs.filter((x) => x.id_payment && x.mean_name === 'Epayco');
        const zeroRegs = pilotEvRegs.filter((x) => !x.id_payment);

        if (manualLinks.length > 0) {
          statusCategory = 'INTENT_DESVINCULADO_ESPEJO_MANUAL';
          subCategory = 'Reingresado con pago manual espejo';
          for (const ml of manualLinks) {
            if (!manualMirrorMap.has(ml.id_payment)) {
              const batchAll = evByPay.get(ml.id_payment) || [];
              manualMirrorMap.set(ml.id_payment, {
                man_id: ml.id_payment,
                man_mean: ml.mean_name,
                man_val: Number(ml.pay_value),
                man_date: ml.pay_date ? new Date(ml.pay_date).toISOString() : null,
                man_ref: ml.payment_reference || '',
                man_batch_size: batchAll.length,
                mirrored_regs: new Map(),
              });
            }
            const mm = manualMirrorMap.get(ml.id_payment);
            mm.mirrored_regs.set(ml.id_event_registration, {
              id_event_registration: ml.id_event_registration,
              er_value: Number(ml.er_value),
              ep_id: dbp.id_payment,
              ep_val: gross,
              pilot_name: it?.pilot_name || '',
              league_name: it?.league_name || '',
              event_name: it?.event_name || productGroup,
            });
          }
        } else if (zeroRegs.length > 0 && epaycoLinks.length === 0) {
          statusCategory = 'INTENT_DESVINCULADO_CERO';
          subCategory = 'Inscrito manualmente en $0 (falsa exoneración)';
        } else {
          statusCategory = 'INTENT_DESVINCULADO_AJUSTE';
          subCategory = 'Ajuste / segundo pago ePayco no enlazado';
        }

        unlinkedIntents.push({
          id_payment: dbp.id_payment,
          epayco_ref: refPayco,
          ref_cliente: refCli,
          date: csvDateToIso(r['Fecha']),
          gross,
          net,
          fee,
          franchise: r['Franquicia'],
          bank: r['Banco'],
          desc,
          status_category: statusCategory,
          sub_category: subCategory,
          intent_status: it?.status || 'NO_INTENT',
          intent_error: it?.error_message || '',
          id_event: it?.clean_event_id || '',
          event_name: it?.event_name || productGroup,
          event_date: it?.event_date ? new Date(it.event_date).toISOString() : null,
          modality: it?.modality_name || (productGroup === 'Enduro FIM 2026' ? 'Enduro' : 'GP Colombia'),
          id_pilot: it?.id_pilot || null,
          pilot_name: (it?.pilot_name || '').trim(),
          document_identification: it?.document_identification || r['Documento'] || '',
          club_name: it?.club_name || '',
          league_name: it?.league_name || 'Sin Liga / Independiente',
          existing_regs: pilotEvRegs.map((x) => ({
            id_event_registration: x.id_event_registration,
            er_value: Number(x.er_value),
            id_payment: x.id_payment,
            mean_name: x.mean_name,
            pay_value: x.pay_value ? Number(x.pay_value) : null,
            payment_reference: x.payment_reference || '',
          })),
        });
      }

      csvRecords.push({
        ref_payco: refPayco,
        ref_cliente: refCli,
        recibo,
        date: csvDateToIso(r['Fecha']),
        gross,
        net,
        fee,
        franchise: r['Franquicia'],
        bank: r['Banco'],
        estado_csv: r['Estado'],
        product_group: productGroup,
        desc,
        payer_name: `${r['Nombres']} ${r['Apellidos']}`.trim(),
        payer_doc: r['Documento'],
        payer_email: r['Email'],
        db_id_payment: dbp ? dbp.id_payment : null,
        db_state: dbp ? dbp.state : null,
        db_mean: dbp ? dbp.mean_name : null,
        db_value: dbp ? Number(dbp.value) : null,
        status_category: statusCategory,
        sub_category: subCategory,
      });
    }

    const excludedManualEventPayments = Array.from(manualMirrorMap.values()).map((mm) => {
      const mRegs = Array.from(mm.mirrored_regs.values());
      const epSum = mRegs.reduce((a, b) => a + b.ep_val, 0);
      const isFullBatchMirror = mm.mirrored_regs.size === mm.man_batch_size;
      return {
        man_id: mm.man_id,
        man_mean: mm.man_mean,
        man_val: mm.man_val,
        man_date: mm.man_date,
        man_ref: mm.man_ref,
        man_batch_size: mm.man_batch_size,
        mirrored_regs_count: mRegs.length,
        is_full_batch_mirror: isFullBatchMirror,
        epayco_equivalent_sum: epSum,
        diff_man_minus_epayco: mm.man_val - epSum,
        mirrored_regs: mRegs,
      };
    });

    // Verificar si algún pago manual espejo tiene menos inscripciones espejadas que el tamaño del lote
    for (const em of excludedManualEventPayments) {
      if (!em.is_full_batch_mirror) {
        console.log('WARN PARTIAL MIRROR BATCH:', JSON.stringify(em));
      }
    }

    const payload = {
      generated_at: new Date().toISOString(),
      csv_path: CSV_PATH,
      summary: {
        csv_total_rows: csvRecords.length,
        csv_total_gross: Math.round(csvRecords.reduce((a, b) => a + b.gross, 0) * 100) / 100,
        csv_total_net: Math.round(csvRecords.reduce((a, b) => a + b.net, 0) * 100) / 100,
        csv_total_fee: Math.round(csvRecords.reduce((a, b) => a + b.fee, 0) * 100) / 100,
        conciliado_linked_cnt: csvRecords.filter((x) => x.status_category === 'CONCILIADO_LINKED').length,
        conciliado_linked_gross: csvRecords.filter((x) => x.status_category === 'CONCILIADO_LINKED').reduce((a, b) => a + b.gross, 0),
        prueba_cnt: csvRecords.filter((x) => x.status_category === 'PRUEBA_SISTEMA').length,
        prueba_gross: csvRecords.filter((x) => x.status_category === 'PRUEBA_SISTEMA').reduce((a, b) => a + b.gross, 0),
        licencia_desfasada_cnt: mismatchedLicenses.length,
        licencia_desfasada_gross: mismatchedLicenses.reduce((a, b) => a + b.gross, 0),
        unlinked_intents_cnt: unlinkedIntents.length,
        unlinked_intents_gross: unlinkedIntents.reduce((a, b) => a + b.gross, 0),
        excluded_manual_event_payments_cnt: excludedManualEventPayments.length,
        excluded_manual_event_payments_sum: excludedManualEventPayments.reduce((a, b) => a + b.man_val, 0),
        excluded_manual_license_ids: Array.from(CONFIRMED_MANUAL_MIRROR_LICENSE_IDS),
      },
      mismatched_licenses: mismatchedLicenses,
      same_day_license_alerts: SAME_DAY_LICENSE_ALERT_PAIRS,
      unlinked_intents: unlinkedIntents,
      excluded_manual_event_payments: excludedManualEventPayments,
      csv_records: csvRecords,
    };

    fs.writeFileSync(OUTPUT_JSON, JSON.stringify(payload, null, 2), 'utf8');
    console.log('OK Conciliación extraída:', JSON.stringify(payload.summary, null, 2));
  } finally {
    await conn.end();
  }
}

main().catch((err) => {
  console.error('Error:', err);
  process.exit(1);
});
