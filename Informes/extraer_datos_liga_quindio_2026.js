/**
 * Extractor de datos de pagos de licencias e inscripciones de la Liga del Quindío (LIGA_1767899556326)
 * desde la BD en la nube (fcm_db). Genera datos_liga_quindio_2026.json.
 */
const fs = require('fs');
const path = require('path');

const BACKEND_DIR = 'C:\\Users\\USER\\Desktop\\MINERVA SMS\\backend\\Sistema-administrativo-deportivo-FEDEMOTO-Back';
const mysql = require(path.join(BACKEND_DIR, 'node_modules', 'mysql2/promise'));
const OUTPUT_JSON = path.join(__dirname, 'datos_liga_quindio_2026.json');
const LIGA_ID = 'LIGA_1767899556326';

function loadEnv(envPath) {
  const envContent = fs.readFileSync(envPath, 'utf8');
  const env = {};
  for (const line of envContent.split(/\r?\n/)) {
    const m = line.match(/^([^#=]+)=(.*)$/);
    if (m) env[m[1].trim()] = m[2].trim().replace(/^["']|["']$/g, '');
  }
  return env;
}

async function main() {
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
    const [leagues] = await conn.query('SELECT * FROM leagues WHERE id_league = ?', [LIGA_ID]);
    const [clubs] = await conn.query('SELECT id_club, id_league, name, representative, email, cellphone FROM clubs WHERE id_league = ? ORDER BY name ASC', [LIGA_ID]);
    const [priceConfig] = await conn.query('SELECT * FROM price_config');
    const [discountConfig] = await conn.query('SELECT * FROM discount_config');

    // 1. Pagos de licencias APPROVED de pilotos de Quindio
    const [licRows] = await conn.query(`
      SELECT
        p.id_payment, p.id_mean_payment, mp.name AS mean_payment_name,
        p.date AS payment_date, p.create_date AS payment_create_date,
        p.reference, p.state AS payment_state, p.epayco_ref, p.payment_reference,
        p.value AS payment_value,
        lp.id_license_payment,
        l.id_license, l.id_modality, m.name AS modality_name,
        l.license_number, l.state AS license_state, l.type AS license_type,
        l.id_event, ev.name AS event_name, l.value AS license_value, l.policy_type,
        pi.id_pilot, pi.id_document_type, pi.document_identification, pi.name AS pilot_name,
        pi.is_champion, pi.is_subchampion, pi.is_third_place,
        c.id_club, c.name AS club_name,
        mc.card_paid, mc.card_printed
      FROM payments p
      LEFT JOIN mean_payments mp ON mp.id_mean_payment = p.id_mean_payment
      INNER JOIN license_payments lp ON lp.id_payment = p.id_payment
      LEFT JOIN licenses l ON l.id_license = lp.id_license
      LEFT JOIN modalities m ON m.id_modality = l.id_modality
      LEFT JOIN events ev ON ev.id_event = l.id_event
      INNER JOIN pilot_licence pl ON pl.id_license = l.id_license
      INNER JOIN pilots pi ON pi.id_pilot = pl.id_pilot
      INNER JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN (
        SELECT id_pilot, MAX(is_paid) AS card_paid, MAX(is_printed) AS card_printed
        FROM membership_card GROUP BY id_pilot
      ) mc ON mc.id_pilot = pi.id_pilot
      WHERE p.state = 'APPROVED' AND c.id_league = ?
      ORDER BY p.date ASC, p.create_date ASC, p.id_payment ASC, l.id_license ASC
    `, [LIGA_ID]);

    const licPayMap = new Map();
    for (const r of licRows) {
      if (!licPayMap.has(r.id_payment)) {
        licPayMap.set(r.id_payment, {
          id_payment: r.id_payment,
          mean_payment: r.mean_payment_name || 'Otro',
          payment_date: r.payment_date ? new Date(r.payment_date).toISOString() : null,
          payment_create_date: r.payment_create_date ? new Date(r.payment_create_date).toISOString() : null,
          reference: r.reference || '',
          payment_reference: r.payment_reference || '',
          payment_value: Number(r.payment_value || 0),
          pilot: {
            id_pilot: r.id_pilot,
            document_type: r.id_document_type || '',
            document_identification: r.document_identification || '',
            name: (r.pilot_name || '').trim(),
            club_id: r.id_club,
            club_name: r.club_name || '',
            is_champion: Boolean(r.is_champion),
            is_subchampion: Boolean(r.is_subchampion),
            is_third_place: Boolean(r.is_third_place),
            card_paid: Boolean(r.card_paid),
            card_printed: Boolean(r.card_printed),
          },
          licenses: [],
          _seen_lic: new Set(),
        });
      }
      const entry = licPayMap.get(r.id_payment);
      const licId = r.id_license || `ORPHAN_${r.id_license_payment}`;
      if (!entry._seen_lic.has(licId)) {
        entry._seen_lic.add(licId);
        entry.licenses.push({
          id_license: r.id_license,
          modality: r.modality_name || 'Sin modalidad',
          license_number: r.license_number || '',
          license_state: r.license_state || '',
          type: r.license_type || '',
          event_name: r.event_name || null,
          license_value: Number(r.license_value || 0),
          policy_type: r.policy_type || null,
        });
      }
    }
    const licensePayments = Array.from(licPayMap.values()).map((p) => {
      delete p._seen_lic;
      return p;
    });

    // 2. Pagos de inscripciones APPROVED asociados a pilotos del Quindio
    //    Traemos TODAS las inscripciones de cada id_payment involucrado (para detectar lotes y pagos compartidos inter-ligas)
    const [evPayRows] = await conn.query(`
      SELECT
        p.id_payment, mp.name AS mean_payment_name,
        p.date AS payment_date, p.create_date AS payment_create_date,
        p.reference, p.payment_reference, p.value AS payment_value,
        er.id_event_registration, er.id_event, ev.name AS event_name, ev.date AS event_date,
        m.name AS modality_name, er.value AS er_value, er.is_manual, er.state AS er_state,
        pi.id_pilot, pi.document_identification, pi.name AS pilot_name,
        c.id_club, c.name AS club_name, c.id_league AS reg_league_id,
        lg.department AS reg_league_name,
        cat.id_category, cat.name AS category_name, cat.is_promotional,
        erc.is_champion AS cat_is_champion, erc.federation_discount_percentage
      FROM payments p
      LEFT JOIN mean_payments mp ON mp.id_mean_payment = p.id_mean_payment
      INNER JOIN event_registration_payments erp ON erp.id_payment = p.id_payment
      INNER JOIN event_registrations er ON er.id_event_registration = erp.id_event_registration
      INNER JOIN events ev ON ev.id_event = er.id_event
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      INNER JOIN pilots pi ON pi.id_pilot = er.id_pilot
      LEFT JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN leagues lg ON lg.id_league = c.id_league
      LEFT JOIN event_registration_categories erc ON erc.id_event_registration = er.id_event_registration
      LEFT JOIN categories cat ON cat.id_category = erc.id_category
      WHERE p.state = 'APPROVED'
        AND p.id_payment IN (
          SELECT DISTINCT erp2.id_payment
          FROM event_registration_payments erp2
          INNER JOIN event_registrations er2 ON er2.id_event_registration = erp2.id_event_registration
          INNER JOIN pilots pi2 ON pi2.id_pilot = er2.id_pilot
          INNER JOIN clubs c2 ON c2.id_club = pi2.id_club
          WHERE c2.id_league = ?
        )
      ORDER BY p.date ASC, p.create_date ASC, p.id_payment ASC, er.id_event_registration ASC, cat.name ASC
    `, [LIGA_ID]);

    const evPayMap = new Map();
    for (const r of evPayRows) {
      if (!evPayMap.has(r.id_payment)) {
        evPayMap.set(r.id_payment, {
          id_payment: r.id_payment,
          mean_payment: r.mean_payment_name || 'Otro',
          payment_date: r.payment_date ? new Date(r.payment_date).toISOString() : null,
          payment_create_date: r.payment_create_date ? new Date(r.payment_create_date).toISOString() : null,
          reference: r.reference || '',
          payment_reference: r.payment_reference || '',
          payment_value: Number(r.payment_value || 0),
          _all_regs: new Map(),
        });
      }
      const pEntry = evPayMap.get(r.id_payment);
      if (!pEntry._all_regs.has(r.id_event_registration)) {
        pEntry._all_regs.set(r.id_event_registration, {
          id_event_registration: r.id_event_registration,
          id_event: r.id_event,
          event_name: r.event_name || '',
          event_date: r.event_date ? new Date(r.event_date).toISOString() : null,
          modality: r.modality_name || 'Sin modalidad',
          er_value: Number(r.er_value || 0),
          is_manual: Boolean(r.is_manual),
          er_state: r.er_state || '',
          pilot_id: r.id_pilot,
          document_identification: r.document_identification || '',
          pilot_name: (r.pilot_name || '').trim(),
          club_id: r.id_club || null,
          club_name: r.club_name || '',
          league_id: r.reg_league_id || '',
          league_name: r.reg_league_name || '',
          is_quindio: r.reg_league_id === LIGA_ID,
          categories: [],
          _seen_cats: new Set(),
        });
      }
      const regEntry = pEntry._all_regs.get(r.id_event_registration);
      if (r.id_category && !regEntry._seen_cats.has(r.id_category)) {
        regEntry._seen_cats.add(r.id_category);
        regEntry.categories.push({
          id_category: r.id_category,
          name: r.category_name || '',
          is_promotional: Boolean(r.is_promotional),
          is_champion: Boolean(r.cat_is_champion),
          federation_discount_percentage: Number(r.federation_discount_percentage || 0),
        });
      }
    }

    const eventPayments = Array.from(evPayMap.values()).map((p) => {
      const allRegs = Array.from(p._all_regs.values()).map((rg) => {
        delete rg._seen_cats;
        return rg;
      });
      const quindioRegs = allRegs.filter((rg) => rg.is_quindio);
      const otherRegs = allRegs.filter((rg) => !rg.is_quindio);
      const sumAllEr = allRegs.reduce((a, b) => a + b.er_value, 0);
      const sumQuindioEr = quindioRegs.reduce((a, b) => a + b.er_value, 0);
      const isSharedInterLeague = otherRegs.length > 0;
      const quindioAttributedValue = isSharedInterLeague ? sumQuindioEr : p.payment_value;

      return {
        id_payment: p.id_payment,
        mean_payment: p.mean_payment,
        payment_date: p.payment_date,
        payment_create_date: p.payment_create_date,
        reference: p.reference,
        payment_reference: p.payment_reference,
        payment_value: p.payment_value,
        total_regs_in_payment: allRegs.length,
        quindio_regs_in_payment: quindioRegs.length,
        is_batch: allRegs.length > 1,
        is_shared_inter_league: isSharedInterLeague,
        other_leagues: Array.from(new Set(otherRegs.map((o) => o.league_name).filter(Boolean))),
        sum_all_er_value: sumAllEr,
        sum_quindio_er_value: sumQuindioEr,
        quindio_attributed_value: quindioAttributedValue,
        quindio_registrations: quindioRegs,
      };
    });

    // 3. Inscripciones exoneradas ($0, sin pago vinculado en APPROVED)
    const [exemptRows] = await conn.query(`
      SELECT
        er.id_event_registration, er.id_event, ev.name AS event_name, ev.date AS event_date,
        m.name AS modality_name, er.value AS er_value, er.is_manual, er.state AS er_state,
        er.create_date AS er_create_date,
        pi.id_pilot, pi.document_identification, pi.name AS pilot_name,
        c.id_club, c.name AS club_name,
        cat.id_category, cat.name AS category_name, cat.is_promotional,
        erc.is_champion AS cat_is_champion, erc.federation_discount_percentage
      FROM event_registrations er
      INNER JOIN events ev ON ev.id_event = er.id_event
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      INNER JOIN pilots pi ON pi.id_pilot = er.id_pilot
      INNER JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN event_registration_payments erp ON erp.id_event_registration = er.id_event_registration
      LEFT JOIN payments p ON p.id_payment = erp.id_payment AND p.state = 'APPROVED'
      LEFT JOIN event_registration_categories erc ON erc.id_event_registration = er.id_event_registration
      LEFT JOIN categories cat ON cat.id_category = erc.id_category
      WHERE c.id_league = ? AND p.id_payment IS NULL
      ORDER BY ev.date ASC, pi.name ASC, cat.name ASC
    `, [LIGA_ID]);

    const exemptMap = new Map();
    for (const r of exemptRows) {
      if (!exemptMap.has(r.id_event_registration)) {
        exemptMap.set(r.id_event_registration, {
          id_event_registration: r.id_event_registration,
          id_event: r.id_event,
          event_name: r.event_name || '',
          event_date: r.event_date ? new Date(r.event_date).toISOString() : null,
          modality: r.modality_name || 'Sin modalidad',
          er_value: Number(r.er_value || 0),
          is_manual: Boolean(r.is_manual),
          er_state: r.er_state || '',
          pilot_id: r.id_pilot,
          document_identification: r.document_identification || '',
          pilot_name: (r.pilot_name || '').trim(),
          club_id: r.id_club,
          club_name: r.club_name || '',
          categories: [],
        });
      }
      if (r.id_category) {
        exemptMap.get(r.id_event_registration).categories.push({
          name: r.category_name || '',
          is_promotional: Boolean(r.is_promotional),
          is_champion: Boolean(r.cat_is_champion),
          federation_discount_percentage: Number(r.federation_discount_percentage || 0),
        });
      }
    }
    const exemptRegistrations = Array.from(exemptMap.values());

    // 4. Eventos organizados por Liga del Quindio y derechos deportivos
    const [organizedEvents] = await conn.query(`
      SELECT ev.id_event, ev.name, ev.date, m.name AS modality, ev.is_rights_paid, ev.public_registration_enabled
      FROM events ev
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      WHERE ev.id_league = ?
      ORDER BY ev.date ASC
    `, [LIGA_ID]);
    const [sportRightPayments] = await conn.query('SELECT * FROM sport_right_payments WHERE id_league = ?', [LIGA_ID]);

    const licTotalRev = licensePayments.reduce((a, b) => a + b.payment_value, 0);
    const licTotalRows = licensePayments.reduce((a, b) => a + b.licenses.length, 0);
    const evTotalAttrRev = eventPayments.reduce((a, b) => a + b.quindio_attributed_value, 0);
    const evUniqueRegs = new Set();
    eventPayments.forEach((p) => p.quindio_registrations.forEach((rg) => evUniqueRegs.add(rg.id_event_registration)));

    const payload = {
      generated_at: new Date().toISOString(),
      source: 'fcm_db (Aiven Cloud MySQL) — Liga del Quindío (APPROVED / Pagada)',
      league: leagues[0] || { id_league: LIGA_ID, department: 'Quindío' },
      clubs,
      price_config: priceConfig,
      discount_config: discountConfig,
      summary: {
        license_unique_payments: licensePayments.length,
        license_rows: licTotalRows,
        license_revenue: licTotalRev,
        event_unique_payments: eventPayments.length,
        event_paid_registrations: evUniqueRegs.size,
        event_revenue_attributed: evTotalAttrRev,
        event_exempt_registrations: exemptRegistrations.length,
        grand_total_revenue: licTotalRev + evTotalAttrRev,
      },
      license_payments: licensePayments,
      event_payments: eventPayments,
      exempt_registrations: exemptRegistrations,
      organized_events: organizedEvents,
      sport_right_payments: sportRightPayments,
    };

    fs.writeFileSync(OUTPUT_JSON, JSON.stringify(payload, null, 2), 'utf8');
    console.log(
      `OK Liga Quindío -> Licencias: ${licensePayments.length} pagos (${licTotalRows} lic.) = $${licTotalRev.toLocaleString('es-CO')} | ` +
      `Inscripciones: ${eventPayments.length} pagos (${evUniqueRegs.size} inscr. pagas + ${exemptRegistrations.length} exon.) = $${evTotalAttrRev.toLocaleString('es-CO')} | ` +
      `Gran Total: $${(licTotalRev + evTotalAttrRev).toLocaleString('es-CO')}`
    );
  } finally {
    await conn.end();
  }
}

main().catch((err) => {
  console.error('Error extrayendo datos de Quindío:', err);
  process.exit(1);
});
