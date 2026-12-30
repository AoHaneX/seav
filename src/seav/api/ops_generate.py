"""document.plan, document.generate: a first CV for a job from the whole library, measured and improved (ADR 0027).

SeaV does what needs no model (reading the whole library, ranking, keeping what structures a career, estimating the
room, measuring the print, laying out, checking); the assistant does what does (rewriting the hook, translating,
choosing between two good options). `plan` writes nothing; `generate` creates a new CV (never touches the profile or
another CV), selects, applies the theme, lets `document.improve` measure and fill, and answers in a few lines.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Mapping
from datetime import date
from typing import Any

from .. import checks, coverage, cv_manager, density, generate, generation_prefs, model, suivi
from .agent import op
from .core import ApiError, Args, Call, Session
from .ops_check import review
from .ops_document import HOOK_LIMIT, _apply_select, _create, _cv_profile
from .ops_improve import NOT_REQUESTED, Plan, _improve, _status, theme_of

OFFER_LIMIT = 6000
KEPT_SHOWN = 6  # lines of `kept` and `left_out` of a compact answer
# said by document.diagnose, not by a short answer: a print that was not made, advice on what the library still holds
ADVICE_ISSUES = ("measure.", "layout.text_below_comfort", "content.unused_", "content.experience_thin")


def _flag(args: Args, name: str, preference: bool) -> bool:
    return args.flag(name, preference)


class Options:
    """What a call asks, over the preferences of the workspace (an explicit argument always wins)."""

    def __init__(self, call: Call, args: Args) -> None:
        prefs = generation_prefs.get(call.root)
        self.prefs = prefs
        self.title = args.text("job_title", limit=200).strip()
        self.offer = args.text("offer", limit=OFFER_LIMIT).strip()
        if not self.title and not self.offer:
            raise ApiError("invalid_input", "Donnez « offer » (le texte de l’offre) ou « job_title » (le poste visé).")
        self.strategy_name = args.choice("strategy", generate.STRATEGIES, default=prefs["strategy"])
        self.weights = args.mapping("weights")
        self.max_pages = args.integer("max_pages", prefs["max_pages"], low=1, high=model.MAX_PAGES_LIMIT) or 1
        self.preferred = min(
            self.max_pages, args.integer("preferred_pages", prefs["preferred_pages"], low=1, high=4) or 1
        )
        asked = args.integer("target_fill", prefs["target_fill"], low=50, high=100) or 92
        self.target = max(density.TARGET_MIN, min(density.TARGET_MAX, asked))
        self.min_fill = args.integer("min_fill", 80, low=40, high=100) or 80
        include = prefs["include"]
        self.transferable = _flag(args, "include_transferable_skills", include["transferable_skills"])
        self.important = _flag(args, "include_important_experiences", include["important_experiences"])
        self.projects = _flag(args, "include_relevant_projects", include["projects"])
        self.certifications = _flag(args, "include_certifications", include["certifications"])
        self.complements = _flag(args, "include_complements", include["complements"])
        auto = prefs["autonomy"]
        self.enrich = _flag(args, "allow_content_enrichment", auto["enrich"])
        self.optimize = _flag(args, "optimize_layout", auto["layout"])
        formats = args.strings("formats", limit=2) or (
            prefs["formats"] if auto["both_formats"] else prefs["formats"][:1]
        )
        unknown = [name for name in formats if name not in model.FORMATS]
        if unknown:
            raise ApiError(
                "invalid_input", f"Format(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(model.FORMATS)})."
            )
        self.formats = list(dict.fromkeys(formats))
        self.explain = args.flag("explain")
        self.theme = args.text("theme", limit=80).strip() or (prefs["theme"] if auto["preferred_theme"] else "")
        self.kind = args.choice("cv_type", model.CV_TYPES, default="unique" if auto["application_cvs"] else "reference")
        self.name = args.text("name", limit=cv_manager.NAME_MAX_LENGTH + 20).strip()
        self.hook = args.text("hook", limit=HOOK_LIMIT).strip()
        self.language = args.text("language", limit=8).strip()
        self.library = args.text("library", limit=8).strip()


def _library(session: Session, options: Options) -> str:
    return session.code(
        Args({"library": options.library or options.language} if options.library or options.language else {})
    )


def _compose(session: Session, code: str, options: Options) -> tuple[dict[str, Any], generate.Plan]:
    profile = session.profile(code)
    blank = cv_manager.blank_cv(profile, "plan", "plan", 1, code)
    listed = coverage.nodes(profile, blank, options.formats[0])
    plan = generate.plan_for(
        profile,
        listed,
        offer=options.offer,
        title=options.title,
        strategy=generate.strategy_of(options.strategy_name, options.weights),
        max_pages=options.max_pages,
        preferred_pages=options.preferred,
        target_fill=options.target,
        transferable=options.transferable,
        important_experiences=options.important,
        projects=options.projects,
        certifications=options.certifications,
        complements=options.complements,
    )
    return profile, plan


def _kept(plan: generate.Plan) -> list[str]:
    return [
        f"{pick.node.short} (niveau {pick.level}{', ' + pick.reason if pick.reason else ''})"
        for pick in plan.picks
        if pick.node.part in ("missions", "item") and pick.level in (1, 3)
    ][:KEPT_SHOWN]


def _left_out(plan: generate.Plan) -> list[str]:
    return [
        f"{pick.node.short} (score {round(pick.score)})"
        for pick in plan.left
        if pick.node.part != "item" or pick.node.rubric != "competences"
    ][:KEPT_SHOWN]


def _estimate(plan: generate.Plan) -> dict[str, Any]:
    return {
        "lines": plan.lines,
        "pages": round(plan.lines / generate.LINES_PER_PAGE, 1),
        "fill": plan.fill_estimate,
        "basis": "estimate",
    }


def _advice(plan: generate.Plan, options: Options) -> list[str]:
    said = []
    match = plan.match
    if plan.asked and match["level"] != "strong":
        said.append(
            f"Correspondance {'faible' if match['level'] == 'weak' else 'partielle'} : {match['covered']} compétence(s) demandée(s) "
            f"sur {match['asked']} sont dans le profil. La proposition est la meilleure possible sans rien inventer."
        )
    if plan.missing:
        said.append(
            f"Demandé par l’offre et absent du profil : {', '.join(plan.missing)}. Ne pas l’inventer ; à ajouter (items.add) seulement si la personne le possède."
        )
    if plan.near:
        close = "; ".join(f"{asked} ← {', '.join(owned)}" for asked, owned in plan.near.items())
        said.append(
            f"Proche de ce que le profil dit (compétences transférables, jamais une maîtrise affirmée) : {close}."
        )
    return said


def _plan_view(plan: generate.Plan, profile: Mapping[str, Any], options: Options) -> dict[str, Any]:
    view: dict[str, Any] = {
        "selected": plan.counts(profile),
        "estimate": _estimate(plan),
        "pages": plan.pages,
        "match": plan.match,
        "missing_skills": plan.missing,
        "transferable_from": plan.near,
        "kept": _kept(plan),
        "left_out": _left_out(plan),
        "recommendations": _advice(plan, options),
    }
    if plan.hook:
        view["hook_suggestion"] = plan.hook
    if options.explain:
        view["items"] = [
            {
                "id": pick.node.id,
                "rubric": pick.node.rubric,
                "part": pick.node.part,
                "label": pick.node.short,
                "level": pick.level,
                **pick.readings,
                "matched_offer_keywords": list(pick.matched),
                "transferable_skills": list(pick.transferable),
                "reason": pick.reason,
            }
            for pick in plan.picks
        ]
    return view


@op("document.plan")
def document_plan(call: Call) -> dict[str, Any]:
    """The first composition of a CV for a job, from the whole library, writing nothing. Give `offer` (the text) and/or
    `job_title`; `strategy` balanced (default) | targeted | career | technical | generalist | custom (+ `weights`
    {offer, transfer, value, complement}); `max_pages`, `target_fill`, `include_transferable_skills`,
    `include_important_experiences`, `include_relevant_projects`, `include_certifications`, `include_complements`
    (defaults: the preferences of the workspace, prefs.get). Answer: `selected` (counts), `estimate` (an order of
    magnitude, never a measure), `match` (strong | partial | weak), `missing_skills` (asked, absent from the profile),
    `close_to`, `kept`, `left_out`, `hook_suggestion`, `select` (the arguments of document.select that build it); `explain:
    true` adds every pick with its separate readings (offer_relevance, transferable_relevance, professional_value,
    complementarity: 0-100, by 5)."""
    args = call.args
    session = call.read()
    options = Options(call, args)
    code = _library(session, options)
    args.finish()
    profile, plan = _compose(session, code, options)
    return {
        "library": code,
        "strategy": options.strategy_name,
        **_plan_view(plan, profile, options),
        "select": plan.select,
    }


# ------------------------------------------------------------------------------------------------ generate


def _layout(report: Mapping[str, Any]) -> dict[str, Any]:
    after = report.get("after") or {}
    return {key: after[key] for key in ("pages", "fill", "font_pt") if after.get(key)}


def _improvement(
    call: Call, session: Session, cv_id: str, options: Options, mode: str, offer: str, keep: frozenset[str]
) -> tuple[Session, dict[str, Any]]:
    """One measured improvement of the new CV, applied to it (no confirmation: the CV is ours, the library is untouched)."""
    cv = session.work.cvs[cv_id]
    profile = copy.deepcopy(_cv_profile(session, cv))
    snapshot = copy.deepcopy(cv)
    theme = theme_of(session)
    call.close()
    plan = Plan(mode, "auto", options.formats, options.target, False, offer, frozenset(), 3, False, None, None, keep)
    done = _improve(call.root, cv_id, profile, snapshot, plan, theme)
    session = call.reopen_for_write()
    if done.get("refusal"):
        return session, done
    outcome = done["outcome"]
    _, live = session.cv(Args({"cv": cv_id}))
    if live != snapshot or _cv_profile(session, live) != profile:
        raise ApiError("conflict", "Le CV ou sa bibliothèque ont changé pendant la génération : relancez-la.")
    for step in done["steps"]:
        _apply_select(profile, live, Args(step["select"]))
    if outcome is not None and outcome.ok:
        density.apply(live, outcome)
    session.commit(f"CV « {cv_id} » : généré ({mode})", cv=cv_id)
    return session, done


@op("document.generate", write=True)
def document_generate(call: Call) -> dict[str, Any]:
    """A whole CV for a job in ONE call: plan (document.plan), create a NEW CV (type `unique` by default: the profile and
    the other CVs are never touched), select, give the preferred theme (`theme`), set the hook (`hook`: yours; else a
    plain suggestion made of what the CV prints, to be reworded), then, with `optimize_layout`, measure the print and
    fill or reduce it to `target_fill` (`allow_content_enrichment` may add what the library holds; what the offer asks or
    what structures a career is never taken out; the work stops at no progress or a regression and keeps the best state).
    Without a print engine the CV is still made and checked on its content, the layout figures say `unavailable`, and
    nothing is removed for want of a measure. Arguments: those of document.plan plus `name`, `formats` (default: the
    preferences), `max_pages`, `language`/`library`. Answer (short): `cv`, `selected`, `layout` {pages, fill, font_pt,
    measurement_status}, `issues`, `missing_skills`, `status` ready | ready_unmeasured | needs_attention,
    `recommendations`. `dry_run` makes nothing and gives the plan."""
    args = call.args
    session = call.write()
    options = Options(call, args)
    code = _library(session, options)
    args.finish()
    started = time.monotonic()
    profile, plan = _compose(session, code, options)
    view = _plan_view(plan, profile, options)
    if call.dry_run:
        return {"library": code, "applied": False, "dry_run": True, **view, "select": plan.select}
    stamp = date.today().strftime("%d/%m")
    name = options.name or f"{options.title or 'CV'} {stamp}"
    taken = set(cv_manager.names(session.work.cvs).values())
    base, number = name, 1
    while cv_manager.name_problem(name, taken):
        number += 1
        name = f"{base} {number}"
    hook = options.hook or plan.hook
    made = Args(
        {
            "name": name,
            "library": code,
            "title": options.title,  # never made up from the offer: without job_title it stays empty and is advised
            "hook": hook,
            "max_pages": plan.pages,
            "type": options.kind,
            "format": options.formats[0],
            **({"theme": options.theme} if options.theme else {}),
        }
    )
    cv_id, cv = _create(session, made)
    made.finish()
    if not options.title:
        cv["titre"] = ""  # the creation names the title after the CV: a title is the user's or the offer's, not ours
    cv_profile = _cv_profile(session, cv)
    _apply_select(cv_profile, cv, Args({**plan.select, "mode": "add", "layout": "both"}))
    session.commit(f"CV « {cv_id} » généré pour « {options.title or 'une offre'} »", cv=cv_id)
    keep = frozenset(
        [
            *(p.node.id for p in plan.picks if p.priority <= generate.ESSENTIAL),
            *(p.node.parent for p in plan.picks if p.priority <= generate.ESSENTIAL and p.node.parent),
        ]
    )
    measurement, layout, report = NOT_REQUESTED, {}, {}
    steps: list[str] = []
    if options.optimize:
        offer = options.offer or options.title
        session, done = _improvement(call, session, cv_id, options, "full" if options.enrich else "layout", offer, keep)
        report = done.get("report", {})
        if refusal := done.get("refusal"):
            measurement = {"render_unavailable": "unavailable"}.get(refusal["verdict"], refusal["verdict"])
        else:
            measurement = _status(done["measures"], options.formats[0])["measurement_status"]
            layout = _layout(report)
            steps.append(f"mise en page : {report.get('stopped', 'done')}")
            fills = list((layout.get("fill") or {}).values())
            if options.enrich and fills and min(fills) < options.min_fill:
                session, again = _improvement(call, session, cv_id, options, "enrich", "", keep)
                if not again.get("refusal"):
                    report = again["report"]
                    layout = _layout(report)
                    steps.append(f"enrichissement : {report.get('stopped', 'done')}")
    live = session.work.cvs[cv_id]
    checked = review(session, cv_id, live)
    waiting = [row["label"] for row in suivi.pending_for_cv(_cv_profile(session, live), live)]
    found = [
        *(report.get("after") or {}).get("issues", ()),
        *(i["id"] for i in checked["findings"] if i.get("severity") == checks.BLOQUANT),
    ]
    issues = [name for name in dict.fromkeys(found) if not name.startswith(ADVICE_ISSUES)]
    status = "needs_attention" if issues or waiting else "ready" if measurement == "measured" else "ready_unmeasured"
    result: dict[str, Any] = {
        "cv": cv_id,
        "library": code,
        "applied": True,
        "type": cv_manager.cv_type(live),
        "selected": plan.counts(profile),
        "layout": {**layout, "measurement_status": measurement},
        "issues": issues,
        "missing_skills": plan.missing,
        "match": plan.match,
        "hook": {"text": hook, "source": "agent" if options.hook else "template" if hook else "none"},
        "status": status,
        "ready_for_final": checked["ready_for_final"],
        "seconds": round(time.monotonic() - started, 1),
    }
    if measurement != "measured":
        result["estimate"] = _estimate(plan)
    if waiting:
        result["to_confirm_shown"] = waiting[:KEPT_SHOWN]
    recommendations = _advice(plan, options)
    if measurement not in ("measured", NOT_REQUESTED):
        recommendations.append(
            "Mise en page non mesurée (moteur PDF indisponible) : la composition est complète ; relancez document.improve quand le moteur répond."
        )
    if not options.title:
        recommendations.append("Aucun poste visé donné : le CV n’a pas de titre (document.set, title).")
    if not options.hook and hook:
        recommendations.append(
            "Accroche proposée automatiquement à partir du contenu : à reformuler (document.set, hook)."
        )
    result["recommendations"] = recommendations
    if steps:
        result["steps"] = steps
    if options.explain:
        result.update({k: v for k, v in view.items() if k in ("kept", "left_out", "items", "transferable_from")})
    return result
