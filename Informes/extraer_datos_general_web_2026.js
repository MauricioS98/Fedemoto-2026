/**
 * Extractor consolidado de pagos APPROVED en plataforma web FEDEMOTO 2026:
 *  1) Todas las Licencias (Nacionales y Por Evento)
 *  2) Todas las Inscripciones de los 4 eventos públicos oficiales (GP Colombia + Enduro FIM 2026)
 *  3) Inscripciones exoneradas ($0, estado Pagada sin pago APPROVED) en esos 4 eventos
 *
 * Genera: datos_general_web_2026.json
 */
const fs = require('fs');
const path = require('path');

const BACKEND_DIR = 'C:\\Users\\USER\\Desktop\\MINERVA SMS\\backend\\Sistema-administrativo-deportivo-FEDEMOTO-Back';
const mysql = require(path.join(BACKEND_DIR, 'node_modules', 'mysql2/promise'));
const OUTPUT_JSON = path.join(__dirname, 'datos_general_web_2026.json');

const TARGET_EVENT_IDS = [
  'EVENT1777582868353', // Gran premio Vitrix (GP Colombia)
  'EVENT1786039621062', // Gran premio BMW Motorrad (GP Colombia)
  'EVENT1792601425443', // GRAN PREMIO IRC (GP Colombia)
  'EVENT1795638239443', // Enduro FIM 2026 (Enduro)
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
    const [priceConfig] = await conn.query('SELECT * FROM price_config');
    const [discountConfig] = await conn.query('SELECT * FROM discount_config');

    // 1. Pagos de licencias APPROVED (Nacionales y Por Evento)
    const [licRows] = await conn.query(`
      SELECT
        p.id_payment, mp.name AS mean_payment_name,
        p.date AS payment_date, p.create_date AS payment_create_date,
        p.reference, p.payment_reference, p.value AS payment_value,
        lp.id_license_payment,
        l.id_license, l.id_modality, m.name AS modality_name,
        l.license_number, l.state AS license_state, l.type AS license_type,
        l.id_event, ev.name AS event_name, l.value AS license_value, l.policy_type,
        pi.id_pilot, pi.id_document_type, pi.document_identification, pi.name AS pilot_name,
        pi.is_champion, pi.is_subchampion, pi.is_third_place,
        c.name AS club_name, lg.department AS league_name,
        mc.card_paid
      FROM payments p
      LEFT JOIN mean_payments mp ON mp.id_mean_payment = p.id_mean_payment
      INNER JOIN license_payments lp ON lp.id_payment = p.id_payment
      LEFT JOIN licenses l ON l.id_license = lp.id_license
      LEFT JOIN modalities m ON m.id_modality = l.id_modality
      LEFT JOIN events ev ON ev.id_event = l.id_event
      LEFT JOIN pilot_licence pl ON pl.id_license = l.id_license
      LEFT JOIN pilots pi ON pi.id_pilot = pl.id_pilot
      LEFT JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN leagues lg ON lg.id_league = c.id_league
      LEFT JOIN (
        SELECT id_pilot, MAX(is_paid) AS card_paid FROM membership_card GROUP BY id_pilot
      ) mc ON mc.id_pilot = pi.id_pilot
      WHERE p.state = 'APPROVED'
      ORDER BY p.date ASC, p.create_date ASC, p.id_payment ASC, l.id_license ASC
    `);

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
            id_pilot: r.id_pilot || null,
            document_identification: r.document_identification || '',
            name: (r.pilot_name || '').trim(),
            club_name: r.club_name || '',
            league_name: r.league_name || (r.id_pilot ? 'Sin Liga' : 'Licencia eliminada'),
            is_champion: Boolean(r.is_champion),
            is_subchampion: Boolean(r.is_subchampion),
            is_third_place: Boolean(r.is_third_place),
            card_paid: Boolean(r.card_paid),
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
          id_license: r.id_license || null,
          license_deleted: !r.id_license,
          modality: r.modality_name || (r.id_license ? 'Sin modalidad' : 'Licencia eliminada/reemplazada'),
          license_number: r.license_number || '',
          license_state: r.license_state || (r.id_license ? '' : 'DELETED'),
          type: r.license_type || (Number(r.payment_value) <= 60000 ? 'POR_EVENTO_HUERFANA' : 'DESCONOCIDA'),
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

    // 2. Pagos de inscripciones APPROVED en GP Colombia (3 válidas) + Enduro FIM 2026
    const [evMeta] = await conn.query(`
      SELECT ev.id_event, ev.name, ev.date, m.name AS modality, ev.is_fim_multiday, ev.public_registration_enabled
      FROM events ev
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      WHERE ev.id_event IN (?)
      ORDER BY ev.date ASC
    `, [TARGET_EVENT_IDS]);

    const [evPayRows] = await conn.query(`
      SELECT
        p.id_payment, mp.name AS mean_payment_name,
        p.date AS payment_date, p.create_date AS payment_create_date,
        p.reference, p.payment_reference, p.value AS payment_value,
        er.id_event_registration, er.id_event, ev.name AS event_name, ev.date AS event_date,
        m.name AS modality_name, er.value AS er_value, er.is_manual, er.state AS er_state,
        pi.id_pilot, pi.document_identification, pi.name AS pilot_name,
        c.name AS club_name, lg.department AS league_name,
        cat.id_category, cat.name AS category_name, cat.is_promotional,
        erc.is_champion AS cat_is_champion, erc.federation_discount_percentage
      FROM payments p
      LEFT JOIN mean_payments mp ON mp.id_mean_payment = p.id_mean_payment
      INNER JOIN event_registration_payments erp ON erp.id_payment = p.id_payment
      INNER JOIN event_registrations er ON er.id_event_registration = erp.id_event_registration
      INNER JOIN events ev ON ev.id_event = er.id_event
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      LEFT JOIN pilots pi ON pi.id_pilot = er.id_pilot
      LEFT JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN leagues lg ON lg.id_league = c.id_league
      LEFT JOIN event_registration_categories erc ON erc.id_event_registration = er.id_event_registration
      LEFT JOIN categories cat ON cat.id_category = erc.id_category
      WHERE p.state = 'APPROVED' AND er.id_event IN (?)
      ORDER BY ev.date ASC, p.date ASC, p.id_payment ASC, er.id_event_registration ASC, cat.name ASC
    `, [TARGET_EVENT_IDS]);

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
          _regs: new Map(),
        });
      }
      const pEntry = evPayMap.get(r.id_payment);
      if (!pEntry._regs.has(r.id_event_registration)) {
        pEntry._regs.set(r.id_event_registration, {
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
          club_name: r.club_name || '',
          league_name: r.league_name || 'Sin Liga / Independiente',
          categories: [],
          _seen_cats: new Set(),
        });
      }
      const regEntry = pEntry._regs.get(r.id_event_registration);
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
      const regs = Array.from(p._regs.values()).map((rg) => {
        delete rg._seen_cats;
        return rg;
      });
      return {
        id_payment: p.id_payment,
        mean_payment: p.mean_payment,
        payment_date: p.payment_date,
        payment_create_date: p.payment_create_date,
        reference: p.reference,
        payment_reference: p.payment_reference,
        payment_value: p.payment_value,
        is_batch: regs.length > 1,
        sum_er_value: regs.reduce((a, b) => a + b.er_value, 0),
        registrations: regs,
      };
    });

    // 3. Inscripciones exoneradas ($0, Pagada sin pago APPROVED) en los 4 eventos
    const [exemptRows] = await conn.query(`
      SELECT
        er.id_event_registration, er.id_event, ev.name AS event_name, ev.date AS event_date,
        m.name AS modality_name, er.value AS er_value, er.is_manual, er.state AS er_state,
        pi.id_pilot, pi.document_identification, pi.name AS pilot_name,
        c.name AS club_name, lg.department AS league_name,
        cat.id_category, cat.name AS category_name, cat.is_promotional,
        erc.is_champion AS cat_is_champion, erc.federation_discount_percentage
      FROM event_registrations er
      INNER JOIN events ev ON ev.id_event = er.id_event
      LEFT JOIN modalities m ON m.id_modality = ev.id_modality
      LEFT JOIN pilots pi ON pi.id_pilot = er.id_pilot
      LEFT JOIN clubs c ON c.id_club = pi.id_club
      LEFT JOIN leagues lg ON lg.id_league = c.id_league
      LEFT JOIN event_registration_payments erp ON erp.id_event_registration = er.id_event_registration
      LEFT JOIN payments p ON p.id_payment = erp.id_payment AND p.state = 'APPROVED'
      LEFT JOIN event_registration_categories erc ON erc.id_event_registration = er.id_event_registration
      LEFT JOIN categories cat ON cat.id_category = erc.id_category
      WHERE er.id_event IN (?) AND p.id_payment IS NULL
      ORDER BY ev.date ASC, pi.name ASC, cat.name ASC
    `, [TARGET_EVENT_IDS]);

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
          club_name: r.club_name || '',
          league_name: r.league_name || 'Sin Liga / Independiente',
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

    const licRev = licensePayments.reduce((a, b) => a + b.payment_value, 0);
    const licCount = licensePayments.reduce((a, b) => a + b.licenses.length, 0);
    const evRev = eventPayments.reduce((a, b) => a + b.payment_value, 0);
    const evRegCount = new Set(eventPayments.flatMap((p) => p.registrations.map((rg) => rg.id_event_registration))).size;

    const payload = {
      generated_at: new Date().toISOString(),
      source: 'fcm_db (Aiven Cloud MySQL) — Licencias + GP Colombia + Enduro FIM 2026 (APPROVED)',
      target_events: evMeta,
      price_config: priceConfig,
      discount_config: discountConfig,
      summary: {
        license_unique_payments: licensePayments.length,
        license_rows: licCount,
        license_revenue: Math.round(licRev * 100) / 100,
        event_unique_payments: eventPayments.length,
        event_paid_registrations: evRegCount,
        event_revenue: Math.round(evRev * 100) / 100,
        event_exempt_registrations: exemptRegistrations.length,
        grand_total_revenue: Math.round((licRev + evRev) * 100) / 100,
      },
      license_payments: licensePayments,
      event_payments: eventPayments,
      exempt_registrations: exemptRegistrations,
    };

    fs.writeFileSync(OUTPUT_JSON, JSON.stringify(payload, null, 2), 'utf8');
    console.log(
      `OK General -> Licencias: ${licensePayments.length} pagos (${licCount} lic.) = $${licRev.toLocaleString('es-CO')} | ` +
      `Inscripciones GP+FIM: ${eventPayments.length} pagos (${evRegCount} pagas + ${exemptRegistrations.length} exon.) = $${evRev.toLocaleString('es-CO')} | ` +
      `Gran Total: $${(licRev + evRev).toLocaleString('es-CO')}`
    );
  } finally {
    await conn.end();
  }
}

main().catch((err) => {
  console.error('Error extrayendo datos generales:', err);
  process.exit(1);
});
