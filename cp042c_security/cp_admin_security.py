"""CP-04.2C1: isolated administrative API boundary; no production registration."""
import json
from sqlalchemy.exc import DBAPIError
from flask import Blueprint, abort, current_app, jsonify, request, Response


def make_campaign_admin_api(*, is_admin, csrf_token, validate_csrf, actor,
                            list_campaigns, save_campaign, transition_campaign, export_csv):
    """Inject trusted app helpers and services. Services receive the authenticated actor.

    This prototype is disabled by default; integration and database privileges are future work.
    """
    bp = Blueprint('cp_admin_api', __name__, url_prefix='/admin/campanhas/api')

    @bp.before_request
    def guard():
        if current_app.config.get('CP_ADMIN_API_ENABLED') is not True:
            abort(404)
        try:
            authorized = is_admin()
        except (TypeError, ValueError, AttributeError):
            authorized = False
        if not authorized:
            abort(403)

    @bp.after_request
    def private(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response

    def payload():
        if request.mimetype != 'application/x-www-form-urlencoded':
            abort(415)
        if request.content_length is None or not 0 < request.content_length <= 20000:
            abort(400)
        if set(request.form.keys()) != {'csrf_token', 'payload'}:
            abort(400)
        if any(len(request.form.getlist(k)) != 1 for k in ('csrf_token', 'payload')):
            abort(400)
        validate_csrf()
        try:
            data = json.loads(request.form['payload'])
        except (ValueError, TypeError, RecursionError):
            abort(400)
        if not isinstance(data, dict):
            abort(400)
        return data

    def authenticated_actor():
        name = actor()
        if not isinstance(name, str) or not name or len(name) > 320:
            abort(403)
        return name

    @bp.get('/csrf')
    def get_csrf():
        return jsonify(csrf_token=csrf_token())

    @bp.get('/campaigns')
    def get_campaigns():
        return jsonify(campaigns=list_campaigns())

    @bp.post('/save')
    def save():
        data = payload()
        if set(data) != {'id', 'name', 'description', 'limit', 'months', 'cents', 'start', 'end'}:
            abort(400)
        try:
            result = save_campaign(data, authenticated_actor())
        except ValueError:
            abort(400)
        except KeyError:
            abort(404)
        except DBAPIError as exc:
            code = getattr(exc.orig, 'sqlstate', None)
            abort({'P0002':404, '23514':409, '23505':409, '22023':400}.get(code, 503))
        return jsonify(id=result)

    @bp.post('/transition')
    def transition():
        data = payload()
        if (set(data) != {'id', 'action', 'confirmed'}
                or data['action'] not in ('suspender', 'encerrar')
                or data['confirmed'] is not True):
            abort(400)
        try:
            result = transition_campaign(data, authenticated_actor())
        except ValueError:
            abort(400)
        except KeyError:
            abort(404)
        except DBAPIError as exc:
            code = getattr(exc.orig, 'sqlstate', None)
            abort({'P0002':404, '23514':409, '23505':409, '22023':400}.get(code, 503))
        return jsonify(status=result)

    @bp.get('/csv/<int:campaign_id>')
    def csv(campaign_id):
        if not 0 < campaign_id <= 999999999999999999:
            abort(404)
        try:
            data = export_csv(str(campaign_id))
        except KeyError:
            abort(404)
        if not isinstance(data, bytes):
            abort(500)
        return Response(data, content_type='text/csv; charset=utf-8', headers={
            'Content-Disposition': f'attachment; filename="campanha-{campaign_id}.csv"'
        })

    return bp