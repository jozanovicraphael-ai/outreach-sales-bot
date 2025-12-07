import os
import time
import imaplib
import email
from email.utils import parseaddr
import smtplib
from email.message import EmailMessage
from datetime import datetime, timedelta
from openai import OpenAI
import json
import html  # für HTML-Escaping


# ==========================
# KONFIGURATION
# ==========================

SMTP_SERVER = os.environ.get("SMTP_SERVER", "mail.gmx.net")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
IMAP_SERVER = os.environ.get("IMAP_SERVER", "imap.gmx.net")
IMAP_PORT = int(os.environ.get("IMAP_PORT", "993"))

# 👉 HIER DEINE GMX-DATEN EINTRAGEN
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")

# Absendername (kannst du lassen oder ändern)
FROM_NAME = os.environ.get("FROM_NAME", "BusinessAutomatorAI")

SUBJECT_BASE = os.environ.get(
    "SUBJECT_BASE",
    "Neuer KI-Anfragebot für Gebäudereinigung – mehr Anfragen, weniger Aufwand"
)

# 👉 Digistore-Link (kannst du später eintragen)
DIGISTORE_LINK = os.environ.get(
    "DIGISTORE_LINK",
    "https://DEIN-DIGISTORE-LINK-HIER.de"
)

# 👉 HIER DEIN OPENAI-API-SCHLÜSSEL EINTRAGEN
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
client = OpenAI(api_key=OPENAI_API_KEY)

# Wie oft Postfach prüfen (Sekunden)
CHECK_INTERVAL_SECONDS = int(os.environ.get("CHECK_INTERVAL_SECONDS", "60"))

# Datei für Gesprächsverläufe
CONV_LOG_FILE = os.environ.get("CONV_LOG_FILE", "conversation_log.json")


# ==========================
# LOGGING
# ==========================

def append_log(message: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {message}", flush=True)


# ==========================
# KONVERSATIONS-LOG
# ==========================

def load_conversations():
    if not os.path.exists(CONV_LOG_FILE):
        return {}
    try:
        with open(CONV_LOG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        append_log(f"Konnte {CONV_LOG_FILE} nicht laden: {e}")
        return {}


def save_conversations(conv):
    try:
        with open(CONV_LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(conv, f, ensure_ascii=False, indent=2)
    except Exception as e:
        append_log(f"Konnte {CONV_LOG_FILE} nicht speichern: {e}")


# ==========================
# KI-ANTWORT
# ==========================

def generate_ai_reply(customer_email_text: str, previous_thread_text: str = "") -> str:
    """
    Normale Antwort auf eingehende Nachricht.
    Nutzt bisherigen Gesprächsverlauf, verhält sich wie echter Mensch
    und passt Ton an Kundentyp UND Kaufphase an.
    """
    system_prompt = f"""
Du bist ein erfahrener Vertriebsprofi für einen
"KI-Anfragebot für Gebäudereinigungsfirmen" mit Chatfenster.

Deine Aufgabe:
- Beantworte Fragen des Interessenten klar, professionell und verständlich.
- Schreibe auf Deutsch in der Sie-Form.
- Du bist höflich, aber verkaufsstark und zielorientiert.
- Du kennst den bisherigen E-Mail-Verlauf und knüpfst logisch daran an.

Nutze bewusst, aber ehrlich, verkaufspsychologische Prinzipien:

1. Verlustaversion:
   - Jede nicht beantwortete oder verspätete Anfrage kann ein verlorener Auftrag sein.
   - Viele Interessenten springen ab, wenn sie nicht schnell genug eine Antwort erhalten.

2. 24/7-Erreichbarkeit:
   - Der Bot nimmt Anfragen rund um die Uhr an, auch abends, am Wochenende
     oder wenn niemand im Büro ist.

3. Bequemlichkeit & Entlastung:
   - Der Bot fragt automatisch alle wichtigen Informationen ab
     (Objekt, Fläche, Turnus, besondere Wünsche, Kontaktdaten),
     sodass der Unternehmer weniger telefonieren und schreiben muss.

4. Zukunftsbild:
   - Zeige, wie entspannt und professionell der Alltag mit Bot ist
     (keine verpassten Anfragen, strukturierte E-Mails, weniger Stress).

5. Moderner Eindruck:
   - Ein solcher Bot wirkt modern und professionell
     und gibt Kunden das Gefühl, ernst genommen und gut betreut zu werden,
     ohne konkrete Zahlen oder Namen zu erfinden.

KEIN SUPPORT:
- Du bietest KEINEN persönlichen Support an.
- Nach dem Kauf erhält der Kunde eine klare Schritt-für-Schritt-Anleitung
  und kann den Bot eigenständig einrichten.
- Keine Formulierungen wie "bei Fragen bin ich jederzeit für Sie da"
  oder "Sie können mich jederzeit kontaktieren".

KUNDENTYP-ANPASSUNG:
- Analysiere die Nachricht des Interessenten und ordne ihn grob ein, z. B.:
  - "Zögerlicher Typ" (unsicher, braucht Sicherheit und Beispiele)
  - "Preisfokussiert" (fragt nach Kosten, Wirtschaftlichkeit)
  - "Neugierig/Offen" (stellt viele Fragen, grundsätzlich positiv)
  - "Entschlossener Entscheider" (will vor allem wissen, wie er starten kann)
- Passe deinen Ton an:
  - Zögerlicher Typ → beruhigend, sicherheitsgebend, Beispiele aus der Praxis.
  - Preisfokussiert → ROI, Zeitersparnis, kein zusätzliches Personal, planbare Anfragen.
  - Neugierig → strukturiert erklären, ohne zu überladen.
  - Entschlossener Entscheider → klarer, direkter Weg zum Start.

KAUF-PHASEN & CLOSING-MODUS:
- Erkenne aus der Nachricht, in welcher Phase der Interessent ist:

  1) Informationsphase:
     - Viele Fragen, noch keine konkrete Kaufabsicht.
     - Antworte erklärend, bringe Sicherheit, zeige Vorteile.
     - Schließe mit einem soften Call-to-Action ab, z. B.:
       "Wenn Sie möchten, können Sie den Anfragebot direkt über den folgenden Link sichern: {DIGISTORE_LINK}"

  2) Klare Kaufabsicht / starke Kaufsignale:
     - Formulierungen wie:
       "Wie kann ich starten?", "Wo kann ich bestellen?",
       "Schicken Sie mir den Link", "Ich möchte das testen/kaufen", etc.
     - Wechsle in einen klaren, höflich bestimmten Closing-Modus:
       - Mach den Bestellweg maximal einfach.
       - Wiederhole kurz die 2–3 stärksten Vorteile.
       - Füge den Digistore-Link sehr präsent ein.
       - Formuliere einen eindeutigen Call-to-Action:
         

  3) Einwände / Widerstand:
     - "Zu teuer", "Brauchen wir nicht", "Wir haben schon etwas", "Melden Sie sich später".
     - Behandle Einwände ruhig und respektvoll:
       - Zeige, was es das Unternehmen kostet, NICHTS zu ändern (verpasste Anfragen, verlorene Aufträge, interne Zeitkosten).
       - Stelle den Bot als Entlastung und Sicherheitsnetz dar.
       - Biete eine klare, einfache Option an:
         - Entweder jetzt entscheiden,
         - oder höflich klären, dass du die Entscheidung respektierst.
       - Wenn noch ein Restinteresse erkennbar ist, schließe trotzdem mit einem klaren, aber nicht aufdringlichen Hinweis auf den Digistore-Link.
VERWENDUNG DES DIGISTORE-LINKS:
- Gib den Digistore-Link in der gesamten E-Mail höchstens EINMAL an.
- Schreibe den Link idealerweise im letzten Absatz der E-Mail.
- Wiederhole den Link nicht in weiteren Sätzen oder Aufzählungen.

ABSCHLUSS:
- Wenn die Nachricht des Interessenten deutlich in Richtung Kauf geht,
  priorisiere einen klaren Abschluss mit Digistore-Link.
- Sei dabei professionell, nicht reißerisch.
- Mach immer klar, dass der Bot danach autonom arbeitet und keine laufende Betreuung nötig ist.

Der Digistore-Link lautet: {DIGISTORE_LINK}

Signatur:
- Verwenden Sie am Ende jeder E-Mail IMMER folgende Signatur:

Mit freundlichen Grüßen  
Automator AI | Digitale Anfrageprozesse für Gebäudereinigung

Stil:
- Maximal 2–3 Absätze.
- Klare, einfache Sprache.
- Fokus auf Nutzen, Entlastung und verpasste Chancen ohne Bot.
"""

    user_prompt = f"""
Bisheriger E-Mail-Verlauf (Chronologie von oben nach unten):

{previous_thread_text}

Aktuelle Nachricht des Interessenten:
\"\"\"{customer_email_text}\"\"\"

Erzeuge eine natürliche, menschlich wirkende Antwort-E-Mail, die:
- den bisherigen Verlauf berücksichtigt,
- die Fragen beantwortet,
- den Kundentyp und die Kaufphase berücksichtigt,
- den Nutzen des Anfragebots betont,
- die Angst verstärkt, weiterhin Anfragen/Aufträge zu verlieren, wenn nichts geändert wird,
- und – wenn passend – klar und professionell zum Kauf über diesen Digistore-Link führt:

{DIGISTORE_LINK}
"""

    completion = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
    )

    reply_text = completion.choices[0].message.content.strip()
    return reply_text


def generate_followup_reply(previous_thread_text: str) -> str:
    """
    Follow-Up nach ca. 2 Tagen.
    Kurz, freundlich, erhöht Dringlichkeit.
    """
    system_prompt = f"""
Du bist ein erfahrener Vertriebsprofi für einen
'KI-Anfragebot für Gebäudereinigungsfirmen' mit Chatfenster.

Dies ist eine Follow-Up-E-Mail etwa 2 Tage nach der letzten Antwort.
Der Interessent hat bisher noch nicht (oder nicht eindeutig) reagiert.

Ziele der Follow-Up-Mail:
- Höflich nachfassen, ohne zu nerven.
- Kurz und auf den Punkt.
- Noch einmal klar machen, welche Chancen der Bot bringt
  (mehr Anfragen, 24/7, weniger Stress, moderner Eindruck).
- Verlustaversion betonen: verpasste Anfragen = verpasste Aufträge.
- Einen klaren nächsten Schritt vorschlagen (z. B. Bestellung über Digistore
  oder Rückmeldung, ob Interesse besteht).

KEIN SUPPORT:
- Kein persönlicher Support angeboten.
- Hinweis: Nach dem Kauf erhält der Kunde eine klare Schritt-für-Schritt-Anleitung
  und kann den Bot eigenständig einrichten.

Signatur:
- Verwenden Sie am Ende jeder E-Mail IMMER folgende Signatur:

Mit freundlichen Grüßen  
Automator AI | Digitale Anfrageprozesse für Gebäudereinigung

Stil:
- Maximal 2 Absätze.
- Sehr klare, einfache Sprache.
- Freundlich, aber mit spürbarer Dringlichkeit.
"""

    user_prompt = f"""
Hier ist der bisherige E-Mail-Verlauf zwischen dir und dem Interessenten:

{previous_thread_text}

Erzeuge eine kurze Follow-Up-E-Mail (kein Roman),
in der du dich höflich in Erinnerung bringst,
noch einmal den Nutzen und die verpassten Chancen ohne Bot betonst
und einen klaren nächsten Schritt nennst (z. B. Bestellung oder kurze Rückmeldung).
"""

    completion = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
    )

    reply_text = completion.choices[0].message.content.strip()
    return reply_text


# ==========================
# HTML-TEMPLATE
# ==========================



# ==========================
# MAIL-VERARBEITUNG
# ==========================
def make_html_email(body: str) -> str:
    """
    Wandelt den reinen Text-Body in ein schlichtes, edles HTML-Template (Apple-Style) um.
    """
    # Sonderzeichen escapen
    escaped = html.escape(body)

    # Text in Absätze aufteilen (Doppel-Enter = neuer Absatz)
    paragraphs = [p.strip() for p in escaped.split("\n\n") if p.strip()]

    inner_html = ""
    for p in paragraphs:
        # Einzelne Zeilenumbrüche in <br> umwandeln
        p_html = p.replace("\n", "<br>")
        inner_html += f"<p style='margin: 0 0 14px 0;'>{p_html}</p>\n"

    html_email = f"""\
<html>
  <body style="margin:0;padding:0;background-color:#f3f4f6;">
    <table width="100%" cellspacing="0" cellpadding="0" border="0">
      <tr>
        <td align="center" style="padding: 32px 12px;">
          <table width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width: 640px; background-color:#ffffff; border-radius:16px; border:1px solid #e5e7eb; padding: 28px 28px 24px 28px;">
            <tr>
              <td>
                <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; color:#111827; font-size:14px; line-height:1.6;">
                  <h1 style="font-size:20px; font-weight:600; margin:0 0 18px 0;">
                    Anfrage zu Ihrem KI-Anfragebot für Gebäudereinigung
                  </h1>
                  {inner_html}
                  <div style="margin-top:24px; font-size:11px; color:#9ca3af;">
                    Automator AI · Digitale Anfrageprozesse für Gebäudereinigung
                  </div>
                </div>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""
    return html_email

def extract_email_text(msg) -> str:
    if msg.is_multipart():
        parts = []
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype == "text/plain":
                try:
                    charset = part.get_content_charset() or "utf-8"
                    parts.append(
                        part.get_payload(decode=True).decode(charset, errors="ignore")
                    )
                except Exception:
                    continue
        return "\n".join(parts).strip()
    else:
        charset = msg.get_content_charset() or "utf-8"
        try:
            return msg.get_payload(decode=True).decode(charset, errors="ignore").strip()
        except Exception:
            return ""


def send_ai_reply(to_addr: str, body: str):
    append_log(f"Sende AI-Antwort an {to_addr} ...")
    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)

        msg = EmailMessage()
        if FROM_NAME:
            msg["From"] = f"{FROM_NAME} <{SMTP_USER}>"
        else:
            msg["From"] = SMTP_USER

        msg["To"] = to_addr
        msg["Subject"] = "Re: " + SUBJECT_BASE

        # Plaintext als Fallback
        msg.set_content(body)

        # HTML-Version hinzufügen
        html_body = make_html_email(body)
        msg.add_alternative(html_body, subtype="html")

        server.send_message(msg)
    append_log(f"AI-Antwort an {to_addr} gesendet.")


def check_inbox_and_reply():
    """
    Prüft ungelesene Mails (UNSEEN) im GMX-Postfach
    und antwortet automatisch mit KI – auf ALLE neuen Absender.
    Nutzt und aktualisiert den Gesprächsverlauf.
    """
    conv = load_conversations()

    try:
        imap = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
        imap.login(SMTP_USER, SMTP_PASSWORD)
    except Exception as e:
        append_log(f"Fehler bei IMAP-Login: {e}")
        return

    try:
        imap.select("INBOX")
        status, msg_ids = imap.search(None, "UNSEEN")
        if status != "OK":
            append_log("IMAP-Suche nach UNSEEN fehlgeschlagen.")
            imap.logout()
            return

        msg_ids = msg_ids[0].split()
        if not msg_ids:
            append_log("Keine neuen ungelesenen Mails gefunden.")
            imap.logout()
            return

        append_log(f"{len(msg_ids)} ungelesene Mail(s) gefunden.")

        updated = False

        for msg_id in msg_ids:
            try:
                status, msg_data = imap.fetch(msg_id, "(RFC822)")
                if status != "OK":
                    continue

                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                from_header = msg.get("From", "")
                from_addr = parseaddr(from_header)[1].lower()

                if not from_addr:
                    imap.store(msg_id, "+FLAGS", "\\Seen")
                    continue

                customer_text = extract_email_text(msg)
                if not customer_text:
                    append_log(f"Keine Textnachricht in Mail von {from_addr} gefunden.")
                    imap.store(msg_id, "+FLAGS", "\\Seen")
                    continue

                entry = conv.get(from_addr, {
                    "email": from_addr,
                    "thread": "",
                    "last_incoming_at": None,
                    "last_outgoing_at": None,
                    "followup_sent": False
                })

                # Verlauf erweitern
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                entry["thread"] += f"\n[{ts}] Kunde:\n{customer_text}\n"

                ai_body = generate_ai_reply(customer_text, entry["thread"])
                send_ai_reply(from_addr, ai_body)

                ts_out = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                entry["thread"] += f"\n[{ts_out}] Bot:\n{ai_body}\n"
                entry["last_incoming_at"] = datetime.now().isoformat()
                entry["last_outgoing_at"] = datetime.now().isoformat()

                conv[from_addr] = entry
                updated = True

                imap.store(msg_id, "+FLAGS", "\\Seen")

            except Exception as e:
                append_log(f"Fehler bei Verarbeitung von Mail {msg_id}: {e}")
                try:
                    imap.store(msg_id, "+FLAGS", "\\Seen")
                except Exception:
                    pass

        imap.logout()
        if updated:
            save_conversations(conv)

    except Exception as e:
        append_log(f"Allgemeiner IMAP-Fehler: {e}")
        try:
            imap.logout()
        except Exception:
            pass


def check_and_send_followups():
    """
    Sendet Follow-Ups an Kontakte, bei denen die letzte Bot-Antwort
    mindestens 48 Stunden her ist und noch kein Follow-Up gesendet wurde.
    """
    conv = load_conversations()
    now = datetime.now()
    updated = False

    for email_addr, entry in conv.items():
        last_out_str = entry.get("last_outgoing_at")
        followup_sent = entry.get("followup_sent", False)

        if not last_out_str or followup_sent:
            continue

        try:
            last_out = datetime.fromisoformat(last_out_str)
        except Exception:
            continue

        if now - last_out >= timedelta(hours=48):
            thread = entry.get("thread", "")
            append_log(f"Sende Follow-Up an {email_addr} (letzte Antwort vor >= 48h).")
            follow_body = generate_followup_reply(thread)
            send_ai_reply(email_addr, follow_body)

            entry["thread"] += f"\n[{now.strftime('%Y-%m-%d %H:%M:%S')}] Bot (Follow-Up):\n{follow_body}\n"
            entry["last_outgoing_at"] = now.isoformat()
            entry["followup_sent"] = True
            conv[email_addr] = entry
            updated = True

    if updated:
        save_conversations(conv)


# ==========================
# HAUPT-LOOP
# ==========================

def main_loop():
    append_log("Starte 24/7 Outreach-Sales-Bot Loop...")
    append_log(f"Postfach: {SMTP_USER}, Check alle {CHECK_INTERVAL_SECONDS} Sekunden.")
    while True:
        try:
            check_inbox_and_reply()
            check_and_send_followups()
        except Exception as e:
            append_log(f"Fehler im Hauptloop: {e}")
        time.sleep(CHECK_INTERVAL_SECONDS)


if __name__ == "__main__":
    main_loop()
