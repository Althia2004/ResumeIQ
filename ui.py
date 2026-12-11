"""Shared Gradio layout and escaped HTML presentation."""
from datetime import datetime
from html import escape

import gradio as gr


def esc(value):
    return escape(str(value), quote=True)


def heading(title, subtitle, action=None):
    with gr.Row(elem_classes="page-heading"):
        gr.HTML(f"<h1>{esc(title)}</h1><p>{esc(subtitle)}</p>", padding=False)
        if action:
            return button(action, primary=True)


def section(title, description=None):
    subtitle = f"<p>{esc(description)}</p>" if description else ""
    gr.HTML(f"<h2>{esc(title)}</h2>{subtitle}", padding=False)


def button(label, primary=False, **kwargs):
    return gr.Button(label, variant="primary" if primary else "secondary",
                     scale=0, min_width=0, **kwargs)


def stats(cards):
    return '<div class="stat-grid">' + "".join(
        f'<div class="stat-card"><div class="stat-label">{esc(label)}</div>'
        f'<strong>{esc(value)}</strong><p>{esc(note)}</p></div>'
        for label, value, note in cards
    ) + "</div>"


BADGE_TONES = {
    "Open": "green", "Scheduled": "green", "Good Fit": "green", "Shortlisted": "green",
    "Requested": "amber", "Under Review": "amber", "Needs follow-up": "amber",
    "Awaiting update": "amber", "Potential Fit": "amber", "Model Not Connected": "amber",
    "Not Selected": "rose", "No Fit": "rose", "Cancelled": "rose", "Screening failed": "rose",
    "Closed": "gray", "Not screened": "gray",
}


def badge(label):
    return f'<span class="badge {BADGE_TONES.get(label, "blue")}">{esc(label)}</span>'


def empty(message):
    return f'<p class="empty-state">{esc(message)}</p>'


def table(headers, rows, *, badges=(), empty_message="No records to show."):
    if not rows:
        return empty(empty_message)
    head = "".join(f'<th scope="col">{esc(label)}</th>' for label in headers)
    body = []
    for row in rows:
        cells = [badge(value) if i in badges else esc(value) for i, value in enumerate(row)]
        body.append(f'<tr><th scope="row">{cells[0]}</th>' +
                    "".join(f"<td>{cell}</td>" for cell in cells[1:]) + "</tr>")
    return (f'<div class="table-scroll" role="region" aria-label="{esc(headers[0])} table" '
            f'tabindex="0"><table><thead><tr>{head}</tr></thead><tbody>'
            + "".join(body) + "</tbody></table></div>")


def date_label(value, *, include_time=False):
    if not value:
        return "Date not set"
    date = datetime.fromisoformat(value)
    day = date.strftime("%b %d, %Y")
    if include_time:
        return f"{day} · {date:%I:%M %p} PHT"
    return day


def navigation(nav, names, panels):
    def show_panel(destination):
        return [gr.update(visible=name == destination) for name in names]

    nav.change(show_panel, nav, panels, queue=False, show_progress="hidden")
