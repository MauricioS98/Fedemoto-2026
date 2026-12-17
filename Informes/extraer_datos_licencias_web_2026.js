/**
 * Extractor de datos de pagos de licencias web (estado APPROVED) desde la BD en la nube FEDEMOTO.
 * Genera datos_pagos_licencias_2026.json evitando doble conteo en pagos multimodalidad.
 */
const fs = require('fs');
const path = require('path');

const BACKEND_DIR = 'C:\\Users\\USER\\Desktop\\MINERVA SMS\\backend\\Sistema-administrativo-deportivo-FEDEMOTO-Back';
const mysql = require(path.join(BACKEND_DIR, 'node_modules', 'mysql2', 'promise'));
const OUTPUT_JSON = path.join(__dirname, 'datos_pagos_licencias_2026.json');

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
    const [meanPayments] = await conn.query('SELECT * FROM mean_payments');

    const [rows] = await conn.query(`
      SELECT
        p.id_payment,
        p.id_mean_payment,
        mp.name AS mean_payment_name,
        p.date AS payment_date,
        p.reference,
        p.state AS payment_state,
        p.epayco_ref,
        p.epayco_transaction_id,
        p.payment_reference,
        p.value AS payment_value,
        p.create_date AS payment_create_date,
        lp.id_license_payment,
        l.id_license,
        l.id_modality,
        m.name AS modality_name,
        l.license_number,
        l.state AS license_state,
        l.type AS license_type,
        l.id_event,
        ev.name AS event_name,
        l.value AS license_value,
        l.policy_type,
        pi.id_pilot,
        pi.id_document_type,
        pi.document_identification,
        pi.name AS pilot_name,
        pi.is_champion,
        pi.is_subchampion,
        pi.is_third_place,
        c.name AS club_name,
        lg.department AS league_name,
        mc.card_paid,
        mc.card_printed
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
        SELECT id_pilot, MAX(is_paid) AS card_paid, MAX(is_printed) AS card_printed
        FROM membership_card
        GROUP BY id_pilot
      ) mc ON mc.id_pilot = pi.id_pilot
      WHERE p.state = 'APPROVED'
      ORDER BY p.date ASC, p.create_date ASC, p.id_payment ASC, l.id_license ASC
    `);

    const paymentsMap = new Map();
    for (const r of rows) {
      if (!paymentsMap.has(r.id_payment)) {
        paymentsMap.set(r.id_payment, {
          id_payment: r.id_payment,
          id_mean_payment: r.id_mean_payment,
          mean_payment: r.mean_payment_name || 'Sin especificar',
          payment_date: r.payment_date ? new Date(r.payment_date).toISOString() : null,
          payment_create_date: r.payment_create_date ? new Date(r.payment_create_date).toISOString() : null,
          reference: r.reference || '',
          payment_state: r.payment_state,
          epayco_ref: r.epayco_ref || '',
          epayco_transaction_id: r.epayco_transaction_id || '',
          payment_reference: r.payment_reference || '',
          payment_value: Number(r.payment_value || 0),
          pilot: {
            id_pilot: r.id_pilot || null,
            document_type: r.id_document_type || '',
            document_identification: r.document_identification || '',
            name: r.pilot_name || '',
            is_champion: Boolean(r.is_champion),
            is_subchampion: Boolean(r.is_subchampion),
            is_third_place: Boolean(r.is_third_place),
            club_name: r.club_name || '',
            league_name: r.league_name || '',
            card_paid: Boolean(r.card_paid),
            card_printed: Boolean(r.card_printed),
          },
          licenses: [],
          _seen_licenses: new Set(),
        });
      }

      const entry = paymentsMap.get(r.id_payment);
      const licId = r.id_license || `ORPHAN_${r.id_license_payment}`;
      if (!entry._seen_licenses.has(licId)) {
        entry._seen_licenses.add(licId);
        entry.licenses.push({
          id_license: r.id_license || null,
          license_deleted: !r.id_license,
          id_modality: r.id_modality,
          modality: r.modality_name || (r.id_license ? 'Sin modalidad' : 'Licencia eliminada/reemplazada'),
          license_number: r.license_number || '',
          license_state: r.license_state || (r.id_license ? '' : 'DELETED'),
          type: r.license_type || (Number(r.payment_value) <= 60000 ? 'POR_EVENTO_HUERFANA' : 'DESCONOCIDA'),
          id_event: r.id_event || null,
          event_name: r.event_name || null,
          license_value: Number(r.license_value || 0),
          policy_type: r.policy_type || null,
        });
      }
    }

    const payments = Array.from(paymentsMap.values()).map((p) => {
      delete p._seen_licenses;
      return p;
    });

    const totalRevenue = payments.reduce((acc, p) => acc + p.payment_value, 0);
    const totalLicenses = payments.reduce((acc, p) => acc + p.licenses.length, 0);

    const payload = {
      generated_at: new Date().toISOString(),
      source: 'fcm_db (Aiven Cloud MySQL) — state = APPROVED',
      summary_raw: {
        unique_approved_payments: payments.length,
        total_license_rows: totalLicenses,
        total_revenue: Math.round(totalRevenue * 100) / 100,
      },
      price_config: priceConfig,
      discount_config: discountConfig,
      mean_payments: meanPayments,
      payments,
    };

    fs.writeFileSync(OUTPUT_JSON, JSON.stringify(payload, null, 2), 'utf8');
    console.log(
      `OK: ${payments.length} pagos APPROVED únicos | ${totalLicenses} licencias cubiertas | Total recaudado: $${totalRevenue.toLocaleString('es-CO')}`
    );
    console.log(`Archivo guardado en: ${OUTPUT_JSON}`);
  } finally {
    await conn.end();
  }
}

main().catch((err) => {
  console.error('Error extrayendo datos:', err);
  process.exit(1);
});
