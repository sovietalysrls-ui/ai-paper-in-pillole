<?php
/**
 * Newsletter settimanale di andreamanini.it (parte del plugin AI Paper in Pillole).
 *
 * Cosa fa:
 * - una volta a settimana, al giorno e all'ora scelti, prende gli articoli
 *   pubblicati negli ultimi 7 giorni e li raggruppa per rubrica;
 * - prepara una mail con titolo, estratto e link di ogni articolo;
 * - la manda con wp_mail (quindi con SMTP2GO, se il plugin SMTP2GO è attivo);
 * - finché "Solo a me" è acceso, la manda solo all'indirizzo di prova;
 * - poi la manda agli iscritti CONFERMATI di Noptin.
 *
 * GDPR:
 * - nessun pixel di tracciamento e nessun link di conteggio: i link portano
 *   direttamente agli articoli, uguali per tutti;
 * - le immagini sono le copertine del sito, uguali per tutti (nessun codice personale);
 * - ogni mail ha il link per disiscriversi con un clic e l'intestazione
 *   List-Unsubscribe (Gmail e Apple Mail mostrano il pulsante "Annulla iscrizione");
 * - chi si disiscrive non riceve più nulla: il plugin CANCELLA il suo indirizzo
 *   da Noptin e tiene solo un'impronta cifrata (hash) dell'indirizzo per non
 *   scrivergli più per errore, senza conservare l'indirizzo in chiaro.
 */

if (!defined('ABSPATH')) {
    exit;
}

const AIPP_NL_OPZIONI = 'aipp_newsletter';
const AIPP_NL_EVENTO = 'aipp_newsletter_controllo';
const AIPP_NL_PROVA = 'prova-disiscrizione@example.invalid';  // indirizzo finto per provare il link

function aipp_nl_opzioni() {
    $o = get_option(AIPP_NL_OPZIONI, array());
    return wp_parse_args(is_array($o) ? $o : array(), array(
        'attiva' => 0,
        'solo_a_me' => 1,
        'email_prova' => get_option('admin_email'),
        'giorno' => 1,            // 1 = lunedì ... 7 = domenica
        'ora' => '08:00',
        'nome_mittente' => 'Andrea Manini - andreamanini.it',
        'oggetto' => 'Le notizie della settimana su andreamanini.it',
        'piede' => "Andrea Manini - andreamanini.it\nRicevi questa mail perché ti sei iscritto alla newsletter sul sito e hai confermato l'iscrizione.",
        'ordine' => "AI Paper in Pillole\nAmazon KDP\nStrumenti utili\nCreator economy\nNews AI\nNuovi modelli AI",
        'quante' => 5,             // quante notizie nella mail; per le altre si rimanda al sito
        'logo' => '',              // vuoto = il logo del sito (Aspetto > Personalizza)
        'ultima_settimana' => '',
        'registro' => array(),
        'disiscritti' => array(),  // impronte sha256 degli indirizzi
    ));
}

function aipp_nl_salva($o) {
    update_option(AIPP_NL_OPZIONI, $o, false);
}

function aipp_nl_log($riga) {
    $o = aipp_nl_opzioni();
    array_unshift($o['registro'], wp_date('d/m/Y H:i') . ' · ' . $riga);
    $o['registro'] = array_slice($o['registro'], 0, 30);
    aipp_nl_salva($o);
}

/* ------------------------------------------------------------------ */
/*  Controllo ogni ora: è il momento di mandarla?                      */
/* ------------------------------------------------------------------ */

add_action('init', function () {
    if (!wp_next_scheduled(AIPP_NL_EVENTO)) {
        wp_schedule_event(time() + 300, 'hourly', AIPP_NL_EVENTO);
    }
});

add_action(AIPP_NL_EVENTO, 'aipp_nl_controlla');

function aipp_nl_controlla() {
    $o = aipp_nl_opzioni();
    if (!$o['attiva']) {
        return;
    }
    $adesso = new DateTime('now', wp_timezone());
    $settimana = $adesso->format('o-W');
    if ($o['ultima_settimana'] === $settimana) {
        return;  // già mandata questa settimana
    }
    list($h, $m) = array_map('intval', explode(':', $o['ora']));
    $quando = (clone $adesso)->setISODate((int) $adesso->format('o'), (int) $adesso->format('W'), (int) $o['giorno'])->setTime($h, $m);
    if ($adesso < $quando) {
        return;
    }
    $esito = aipp_nl_invia($o['solo_a_me'] ? 'prova' : 'tutti');
    $o = aipp_nl_opzioni();
    $o['ultima_settimana'] = $settimana;
    aipp_nl_salva($o);
    aipp_nl_log($esito);
}

/* ------------------------------------------------------------------ */
/*  Contenuto                                                          */
/* ------------------------------------------------------------------ */

function aipp_nl_articoli() {
    $q = get_posts(array(
        'post_type' => 'post', 'post_status' => 'publish', 'numberposts' => 60,
        'date_query' => array(array('after' => '7 days ago', 'inclusive' => true)),
        'orderby' => 'date', 'order' => 'DESC',
    ));
    $o = aipp_nl_opzioni();
    $ordine = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $o['ordine']))));
    $gruppi = array();
    foreach ($q as $p) {
        $cats = get_the_category($p->ID);
        $nome = $cats ? $cats[0]->name : 'Altro';
        foreach ($cats as $c) {          // se ha più categorie, vince quella più in alto nell'ordine
            if (in_array($c->name, $ordine, true)) {
                $nome = $c->name;
                break;
            }
        }
        $gruppi[$nome][] = $p;
    }
    uksort($gruppi, function ($a, $b) use ($ordine) {
        $ia = array_search($a, $ordine, true);
        $ib = array_search($b, $ordine, true);
        $ia = $ia === false ? 99 : $ia;
        $ib = $ib === false ? 99 : $ib;
        return $ia - $ib ?: strcmp($a, $b);
    });
    return $gruppi;
}

/**
 * Le notizie da mettere nella mail: una per rubrica a giro, seguendo l'ordine
 * delle rubriche, partendo dalla più recente di ognuna. Così la selezione è varia
 * e prevedibile (nessuna AI). Restituisce array di [rubrica, articolo].
 */
function aipp_nl_selezione($gruppi, $quante) {
    $scelte = array();
    $code = $gruppi;
    while (count($scelte) < $quante && $code) {
        foreach (array_keys($code) as $nome) {
            if (count($scelte) >= $quante) {
                break;
            }
            $scelte[] = array($nome, array_shift($code[$nome]));
            if (!$code[$nome]) {
                unset($code[$nome]);
            }
        }
    }
    return $scelte;
}

/** Il logo nella testata: quello scelto qui, altrimenti il logo del sito, altrimenti l'icona del sito. */
function aipp_nl_logo() {
    $o = aipp_nl_opzioni();
    if (!empty($o['logo'])) {
        return $o['logo'];
    }
    $id = get_theme_mod('custom_logo');
    if ($id) {
        $url = wp_get_attachment_image_url($id, 'medium');
        if ($url) {
            return $url;
        }
    }
    return get_site_icon_url(128) ?: '';
}

function aipp_nl_html($gruppi, $link_disiscrizione) {
    $o = aipp_nl_opzioni();
    $totale = 0;
    foreach ($gruppi as $g) {
        $totale += count($g);
    }
    $sito = esc_url(home_url('/'));
    $logo = aipp_nl_logo();
    $e = 'esc_html';
    // Introduzione scritta dal programma (niente AI: sempre corretta e prevedibile).
    $pezzi = array();
    foreach ($gruppi as $nome => $g) {
        $pezzi[] = count($g) . ' ' . $nome;
    }
    $quante = max(1, (int) $o['quante']);
    $scelte = aipp_nl_selezione($gruppi, $quante);
    if (!$totale) {
        $intro = 'Questa settimana non sono usciti articoli nuovi.';
    } elseif ($totale > count($scelte)) {
        $intro = sprintf('Questa settimana sul sito sono usciti %d articoli (%s). Qui trovi una selezione di %d, scelte tra le varie rubriche. Tutti gli altri sono sul sito.', $totale, implode(', ', $pezzi), count($scelte));
    } else {
        $intro = sprintf('Questa settimana sul sito sono usciti %d articoli. Eccoli.', $totale);
    }
    $corpo = '';
    foreach ($scelte as $sc) {
        list($nome, $p) = $sc;
        $link = esc_url(get_permalink($p));
        $img = get_the_post_thumbnail_url($p, 'medium');
        $estratto = $p->post_excerpt ? $p->post_excerpt : wp_trim_words(wp_strip_all_tags($p->post_content), 35);
        $corpo .= '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:22px 0 0;border-top:1px solid #eee;padding-top:18px"><tr>';
        if ($img) {
            $corpo .= '<td width="110" valign="top" style="padding-right:12px;padding-top:18px"><a href="' . $link . '"><img src="' . esc_url($img) . '" width="100" height="100" alt="" style="display:block;border-radius:6px;object-fit:cover"></a></td>';
        }
        $corpo .= '<td valign="top" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.45;color:#222;padding-top:18px">'
            . '<div style="color:#c8102e;font-size:12px;font-weight:bold;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px">' . $e($nome) . '</div>'
            . '<a href="' . $link . '" style="color:#111;font-weight:bold;text-decoration:none;font-size:16px">' . $e(get_the_title($p)) . '</a>'
            . '<div style="color:#666;font-size:12px;margin:2px 0 6px">' . $e(get_the_date('d/m/Y', $p)) . '</div>'
            . '<div>' . $e($estratto) . '</div>'
            . '<a href="' . $link . '" style="color:#c8102e;font-size:14px">Leggi l\'articolo</a>'
            . '</td></tr></table>';
    }
    if ($totale > count($scelte)) {
        $corpo .= '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:28px 0 6px"><tr><td align="center">'
            . '<a href="' . $sito . '" style="display:inline-block;background:#c8102e;color:#fff;font-family:Arial,sans-serif;font-size:15px;font-weight:bold;text-decoration:none;padding:12px 22px;border-radius:6px">'
            . $e(sprintf('Leggi tutti i %d articoli della settimana sul sito', $totale)) . '</a></td></tr></table>';
    }
    $piede = nl2br($e($o['piede']));
    return '<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>' . $e($o['oggetto']) . '</title></head>'
        . '<body style="margin:0;background:#f2f2f2"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:20px 10px">'
        . '<table role="presentation" width="620" cellpadding="0" cellspacing="0" style="max-width:620px;width:100%;background:#fff;border-radius:8px">'
        . '<tr><td style="background:#111;padding:18px 24px;border-radius:8px 8px 0 0">'
        . ($logo ? '<a href="' . $sito . '"><img src="' . esc_url($logo) . '" alt="andreamanini.it" height="48" style="display:block;height:48px;width:auto;max-width:260px;border:0;margin-bottom:8px"></a>'
                 : '<a href="' . $sito . '" style="color:#fff;font-family:Arial,sans-serif;font-size:20px;font-weight:bold;text-decoration:none">andreamanini.it</a>')
        . '<div style="color:#bbb;font-family:Arial,sans-serif;font-size:13px">Newsletter della settimana · ' . $e(wp_date('d/m/Y')) . '</div></td></tr>'
        . '<tr><td style="padding:20px 24px"><p style="font-family:Arial,sans-serif;font-size:15px;line-height:1.5;color:#222;margin:0">' . $e($intro) . '</p>' . $corpo . '</td></tr>'
        . '<tr><td style="padding:16px 24px;border-top:1px solid #eee;font-family:Arial,sans-serif;font-size:12px;line-height:1.5;color:#777">' . $piede
        . '<br><a href="' . esc_url($link_disiscrizione) . '" style="color:#777">Annulla l\'iscrizione con un clic</a> · <a href="' . esc_url(get_privacy_policy_url() ?: $sito) . '" style="color:#777">Privacy</a></td></tr>'
        . '</table></td></tr></table></body></html>';
}

/* ------------------------------------------------------------------ */
/*  Iscritti e disiscrizione                                           */
/* ------------------------------------------------------------------ */

/** Impronte dei disiscritti => momento della disiscrizione (accetta anche il vecchio formato a elenco). */
function aipp_nl_esclusi($o) {
    $out = array();
    foreach ((array) $o['disiscritti'] as $k => $v) {
        if (is_int($k)) {
            $out[$v] = 0;        // vecchio formato: solo l'impronta
        } else {
            $out[$k] = (int) $v;
        }
    }
    return $out;
}

function aipp_nl_impronta($email) {
    return hash('sha256', strtolower(trim($email)));
}

/** Gli iscritti confermati di Noptin (funziona con le versioni vecchie e nuove). */
function aipp_nl_iscritti() {
    global $wpdb;
    $tabella = $wpdb->prefix . 'noptin_subscribers';
    if ($wpdb->get_var($wpdb->prepare('SHOW TABLES LIKE %s', $tabella)) !== $tabella) {
        return array();
    }
    $colonne = $wpdb->get_col("SHOW COLUMNS FROM `$tabella`", 0);
    $data = in_array('date_created', $colonne, true) ? 'date_created' : "''";
    if (in_array('status', $colonne, true)) {
        $righe = $wpdb->get_results("SELECT email, $data AS creato FROM `$tabella` WHERE status = 'subscribed'");
    } elseif (in_array('active', $colonne, true)) {
        $dove = "active = 0";
        if (in_array('confirmed', $colonne, true)) {
            $dove .= " AND confirmed = 1";   // solo chi ha confermato con la doppia conferma
        }
        $righe = $wpdb->get_results("SELECT email, $data AS creato FROM `$tabella` WHERE $dove");
    } else {
        return array();
    }
    $o = aipp_nl_opzioni();
    $esclusi = aipp_nl_esclusi($o);
    $cambiato = false;
    $buoni = array();
    foreach ($righe as $r) {
        $email = $r->email;
        if (!is_email($email)) {
            continue;
        }
        $h = aipp_nl_impronta($email);
        if (isset($esclusi[$h])) {
            // Si è iscritto di nuovo DOPO la disiscrizione: torna a riceverla.
            $creato = $r->creato ? strtotime(get_gmt_from_date($r->creato) . ' UTC') : 0;
            if ($creato && $creato > $esclusi[$h]) {
                unset($esclusi[$h]);
                $cambiato = true;
            } else {
                continue;
            }
        }
        $buoni[strtolower($email)] = $email;
    }
    if ($cambiato) {
        $o['disiscritti'] = $esclusi;
        aipp_nl_salva($o);
    }
    return array_values($buoni);
}

function aipp_nl_token($email) {
    return hash_hmac('sha256', strtolower(trim($email)), wp_salt('auth') . 'aipp-newsletter');
}

function aipp_nl_link_disiscrizione($email) {
    return add_query_arg(array(
        'aipp_disiscrivi' => rawurlencode(base64_encode(strtolower(trim($email)))),
        't' => aipp_nl_token($email),
    ), home_url('/'));
}

/** Disiscrizione con un clic: link nella mail (GET) e pulsante del programma di posta (POST). */
add_action('init', function () {
    if (empty($_GET['aipp_disiscrivi']) || empty($_GET['t'])) {
        return;
    }
    $email = base64_decode(rawurldecode(wp_unslash($_GET['aipp_disiscrivi'])), true);
    $token = sanitize_text_field(wp_unslash($_GET['t']));
    if (!$email || !is_email($email) || !hash_equals(aipp_nl_token($email), $token)) {
        wp_die('Link di disiscrizione non valido.', 'Newsletter', array('response' => 400));
    }
    if (strtolower($email) === AIPP_NL_PROVA) {
        // Prova dal pannello: il link funziona, ma non si tocca nessun iscritto.
        aipp_nl_log('prova della disiscrizione riuscita (' . ($_SERVER['REQUEST_METHOD'] === 'POST' ? 'pulsante del programma di posta' : 'link nella mail') . ')');
        if ($_SERVER['REQUEST_METHOD'] === 'POST') {
            status_header(200);
            exit;
        }
        wp_die('Prova riuscita: il link di disiscrizione funziona. (Era un indirizzo di prova: nessuno è stato disiscritto.)', 'Newsletter', array('response' => 200));
    }
    aipp_nl_disiscrivi($email);
    if ($_SERVER['REQUEST_METHOD'] === 'POST') {   // List-Unsubscribe-Post: risposta senza pagina
        status_header(200);
        exit;
    }
    wp_die('Fatto: non riceverai più la newsletter di andreamanini.it.', 'Newsletter', array('response' => 200));
});

function aipp_nl_disiscrivi($email) {
    global $wpdb;
    $o = aipp_nl_opzioni();
    $h = aipp_nl_impronta($email);
    $o['disiscritti'] = aipp_nl_esclusi($o);
    $o['disiscritti'][$h] = time();   // quando si è disiscritto
    aipp_nl_salva($o);
    // L'indirizzo viene CANCELLATO da Noptin (iscritto e suoi dati aggiuntivi),
    // non solo segnato come disiscritto. Resta solo l'impronta cifrata qui sopra.
    $tabella = $wpdb->prefix . 'noptin_subscribers';
    if ($wpdb->get_var($wpdb->prepare('SHOW TABLES LIKE %s', $tabella)) === $tabella) {
        $ids = $wpdb->get_col($wpdb->prepare("SELECT id FROM `$tabella` WHERE email = %s", $email));
        foreach ($ids as $id) {
            if (function_exists('delete_noptin_subscriber')) {
                delete_noptin_subscriber((int) $id);   // funzione di Noptin, se c'è
            }
            $meta = $wpdb->prefix . 'noptin_subscriber_meta';
            if ($wpdb->get_var($wpdb->prepare('SHOW TABLES LIKE %s', $meta)) === $meta) {
                $wpdb->delete($meta, array('noptin_subscriber_id' => (int) $id));
            }
        }
        $wpdb->delete($tabella, array('email' => $email));
    }
    aipp_nl_log('una persona si è disiscritta');
}

/* ------------------------------------------------------------------ */
/*  Invio                                                              */
/* ------------------------------------------------------------------ */

function aipp_nl_invia($a_chi) {
    $o = aipp_nl_opzioni();
    $gruppi = aipp_nl_articoli();
    if (!$gruppi) {
        return 'nessun articolo negli ultimi 7 giorni: newsletter non mandata';
    }
    $destinatari = $a_chi === 'prova' ? array($o['email_prova']) : aipp_nl_iscritti();
    if (!$destinatari) {
        return 'nessun iscritto confermato: newsletter non mandata';
    }
    $mittente_nome = $o['nome_mittente'];
    $da = get_option('admin_email');
    $mandate = 0;
    $errori = 0;
    foreach ($destinatari as $email) {
        if (!is_email($email)) {
            continue;
        }
        $link = aipp_nl_link_disiscrizione($email);
        $html = aipp_nl_html($gruppi, $link);
        $intestazioni = array(
            'Content-Type: text/html; charset=UTF-8',
            'From: ' . $mittente_nome . ' <' . $da . '>',
            'List-Unsubscribe: <' . $link . '>',
            'List-Unsubscribe-Post: List-Unsubscribe=One-Click',
        );
        if (wp_mail($email, $o['oggetto'], $html, $intestazioni)) {
            $mandate++;
        } else {
            $errori++;
        }
        if (count($destinatari) > 1) {
            usleep(300000);   // con calma: niente raffiche verso il servizio di invio
        }
    }
    return sprintf('%s: mandate %d mail%s', $a_chi === 'prova' ? 'solo a te' : 'a tutti gli iscritti', $mandate,
        $errori ? ", $errori non partite (controlla il plugin SMTP2GO)" : '');
}

/* ------------------------------------------------------------------ */
/*  Pagina: Impostazioni > Newsletter                                  */
/* ------------------------------------------------------------------ */

add_action('admin_menu', function () {
    add_options_page('Newsletter settimanale', 'Newsletter settimanale', 'manage_options', 'aipp-newsletter', 'aipp_nl_pagina');
});

function aipp_nl_pagina() {
    if (!current_user_can('manage_options')) {
        wp_die('Non hai i permessi per questa pagina.');
    }
    $o = aipp_nl_opzioni();
    $anteprima = '';
    if ($_SERVER['REQUEST_METHOD'] === 'POST') {
        check_admin_referer('aipp_nl');
        $azione = isset($_POST['azione']) ? sanitize_key(wp_unslash($_POST['azione'])) : '';
        if ($azione === 'salva') {
            $o['attiva'] = empty($_POST['attiva']) ? 0 : 1;
            $o['solo_a_me'] = empty($_POST['solo_a_me']) ? 0 : 1;
            $email = sanitize_email(wp_unslash($_POST['email_prova'] ?? ''));
            if (is_email($email)) {
                $o['email_prova'] = $email;
            }
            $g = (int) ($_POST['giorno'] ?? 1);
            $o['giorno'] = ($g >= 1 && $g <= 7) ? $g : 1;
            $ora = sanitize_text_field(wp_unslash($_POST['ora'] ?? ''));
            if (preg_match('#^([01]\d|2[0-3]):([0-5]\d)$#', $ora)) {
                $o['ora'] = $ora;
            }
            $o['nome_mittente'] = sanitize_text_field(wp_unslash($_POST['nome_mittente'] ?? ''));
            $o['oggetto'] = sanitize_text_field(wp_unslash($_POST['oggetto'] ?? ''));
            $o['piede'] = sanitize_textarea_field(wp_unslash($_POST['piede'] ?? ''));
            $o['ordine'] = sanitize_textarea_field(wp_unslash($_POST['ordine'] ?? ''));
            $q = (int) ($_POST['quante'] ?? 5);
            $o['quante'] = ($q >= 1 && $q <= 20) ? $q : 5;
            $o['logo'] = esc_url_raw(trim(wp_unslash($_POST['logo'] ?? '')));
            aipp_nl_salva($o);
            echo '<div class="notice notice-success"><p>Impostazioni salvate.</p></div>';
        } elseif ($azione === 'prova') {
            $esito = aipp_nl_invia('prova');
            aipp_nl_log('invio di prova: ' . $esito);
            echo '<div class="notice notice-info"><p>' . esc_html($esito) . '</p></div>';
        } elseif ($azione === 'anteprima') {
            $anteprima = aipp_nl_html(aipp_nl_articoli(), '#');
        }
        $o = aipp_nl_opzioni();
    }
    $giorni = array(1 => 'lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica');
    $iscritti = count(aipp_nl_iscritti());
    ?>
    <div class="wrap">
        <h1>Newsletter settimanale</h1>
        <p><strong>Stato:</strong> <?php echo $o['attiva'] ? 'attiva' : 'spenta'; ?> ·
           <strong>Destinatari:</strong> <?php echo $o['solo_a_me'] ? 'solo ' . esc_html($o['email_prova']) : esc_html($iscritti) . ' iscritti confermati'; ?> ·
           <strong>Iscritti confermati in Noptin:</strong> <?php echo (int) $iscritti; ?></p>
        <form method="post">
            <?php wp_nonce_field('aipp_nl'); ?>
            <table class="form-table" role="presentation">
                <tr><th>Newsletter attiva</th><td><label><input type="checkbox" name="attiva" value="1" <?php checked($o['attiva']); ?>> parte da sola ogni settimana</label></td></tr>
                <tr><th>Solo a me</th><td><label><input type="checkbox" name="solo_a_me" value="1" <?php checked($o['solo_a_me']); ?>> manda solo all'indirizzo di prova (spegnilo quando vuoi mandarla agli iscritti)</label></td></tr>
                <tr><th><label for="nl_email">Indirizzo di prova</label></th><td><input type="email" id="nl_email" name="email_prova" class="regular-text" value="<?php echo esc_attr($o['email_prova']); ?>"></td></tr>
                <tr><th>Quando</th><td>
                    <select name="giorno"><?php foreach ($giorni as $n => $nome) : ?><option value="<?php echo (int) $n; ?>" <?php selected((int) $o['giorno'], $n); ?>><?php echo esc_html($nome); ?></option><?php endforeach; ?></select>
                    alle <input type="time" name="ora" value="<?php echo esc_attr($o['ora']); ?>">
                    <p class="description">Raccoglie gli articoli degli ultimi 7 giorni. Ultima settimana inviata: <?php echo esc_html($o['ultima_settimana'] ?: 'nessuna'); ?>.</p>
                </td></tr>
                <tr><th><label for="nl_nome">Nome del mittente</label></th><td><input type="text" id="nl_nome" name="nome_mittente" class="regular-text" value="<?php echo esc_attr($o['nome_mittente']); ?>"></td></tr>
                <tr><th><label for="nl_quante">Notizie nella mail</label></th><td><input type="number" id="nl_quante" name="quante" min="1" max="20" value="<?php echo (int) $o['quante']; ?>">
                    <p class="description">Quante notizie mettere nella mail: una per rubrica a giro, nell'ordine qui sotto, partendo dalla più recente. Per le altre c'è il pulsante che porta al sito.</p></td></tr>
                <tr><th><label for="nl_logo">Logo</label></th><td><input type="url" id="nl_logo" name="logo" class="large-text" value="<?php echo esc_attr($o['logo']); ?>" placeholder="vuoto = logo del sito">
                    <?php $l = aipp_nl_logo(); if ($l) : ?><p><img src="<?php echo esc_url($l); ?>" alt="" style="height:48px;background:#111;padding:6px;border-radius:4px"></p><?php endif; ?>
                    <p class="description">Vuoto: usa il logo del sito (Aspetto &gt; Personalizza). Per usarne un altro incolla l'indirizzo di un'immagine della Libreria media. La testata è scura: meglio un logo chiaro o con fondo trasparente.</p></td></tr>
                <tr><th><label for="nl_ogg">Oggetto</label></th><td><input type="text" id="nl_ogg" name="oggetto" class="large-text" value="<?php echo esc_attr($o['oggetto']); ?>"></td></tr>
                <tr><th><label for="nl_piede">Piede della mail</label></th><td><textarea id="nl_piede" name="piede" rows="3" class="large-text"><?php echo esc_textarea($o['piede']); ?></textarea>
                    <p class="description">Chi manda la mail e perché la ricevi. Il link per disiscriversi e quello alla privacy li aggiunge il programma.</p></td></tr>
                <tr><th><label for="nl_ord">Ordine delle rubriche</label></th><td><textarea id="nl_ord" name="ordine" rows="6" class="regular-text"><?php echo esc_textarea($o['ordine']); ?></textarea>
                    <p class="description">Una categoria per riga, nell'ordine in cui compaiono nella mail. Le altre vanno in fondo.</p></td></tr>
            </table>
            <p>
                <button class="button button-primary" name="azione" value="salva">Salva</button>
                <button class="button" name="azione" value="anteprima">Anteprima</button>
                <button class="button" name="azione" value="prova">Manda una prova adesso (solo a me)</button>
            </p>
        </form>
        <?php if ($anteprima) : ?>
            <h2>Anteprima</h2>
            <iframe srcdoc="<?php echo esc_attr($anteprima); ?>" style="width:100%;max-width:700px;height:800px;border:1px solid #ccc;background:#fff"></iframe>
        <?php endif; ?>
        <h2>Prova della disiscrizione</h2>
        <p>Apri questo link: è identico a quello delle mail, ma per un indirizzo finto. Deve comparire «Prova riuscita» e sotto, in «Ultimi invii», la riga «prova della disiscrizione riuscita».</p>
        <p><a class="button" target="_blank" href="<?php echo esc_url(aipp_nl_link_disiscrizione(AIPP_NL_PROVA)); ?>">Prova il link di disiscrizione</a></p>
        <h2>Ultimi invii</h2>
        <ul><?php foreach ((array) $o['registro'] as $r) { echo '<li>' . esc_html($r) . '</li>'; } ?></ul>

        <h2>Guida: cosa si può cambiare</h2>
        <ul style="list-style:disc;padding-left:20px;max-width:800px">
            <li><strong>Newsletter attiva:</strong> se è spenta non parte niente, nemmeno a te.</li>
            <li><strong>Solo a me:</strong> la mail va solo all'indirizzo di prova. Spegnilo quando ci sono iscritti e vuoi mandarla a loro.</li>
            <li><strong>Quando:</strong> giorno e ora di partenza. Il controllo avviene ogni ora, quindi può partire con qualche minuto di ritardo. Una sola volta a settimana.</li>
            <li><strong>Oggetto, nome del mittente, piede:</strong> testi della mail. L'indirizzo che spedisce è quello impostato in WordPress (Impostazioni &gt; Generali) o nel plugin SMTP2GO.</li>
            <li><strong>Logo:</strong> l'immagine in alto nella mail. Se lasci vuoto usa il logo del sito.</li>
            <li><strong>Notizie nella mail:</strong> quante notizie entrano (di base 5). Si sceglie una notizia per rubrica a giro, seguendo l'ordine delle rubriche, la più recente di ognuna. In fondo c'è il pulsante per leggere tutte le altre sul sito.</li>
            <li><strong>Ordine delle rubriche:</strong> quali rubriche hanno la precedenza quando si scelgono le notizie.</li>
            <li><strong>Iscritti:</strong> li gestisce Noptin. Ricevono la mail solo quelli che hanno confermato l'iscrizione.</li>
            <li><strong>Disiscrizione:</strong> automatica con un clic dal link in fondo alla mail. L'indirizzo viene cancellato da Noptin; resta solo un'impronta cifrata (non leggibile) per non scrivergli più. Se quella persona si iscrive di nuovo dal modulo, torna a ricevere la newsletter.</li>
            <li><strong>Tracciamento:</strong> nessuno. Niente pixel, niente link di conteggio. Controlla che anche Noptin e SMTP2GO abbiano il tracciamento di aperture e clic spento.</li>
        </ul>
    </div>
    <?php
}
