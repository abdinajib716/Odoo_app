# -*- coding: utf-8 -*-
{
    "name": "Odoo App",
    "version": "19.0.1.0.0",
    "category": "Tools",
    "summary": "Centralized mobile API module for Odoo app features",
    "description": """
Odoo App
========
Centralized addon for mobile app integrations.
Phase 1 includes authentication endpoints for Flutter mobile clients.
    """,
    "author": "Karshe",
    "website": "https://www.mrk.so",
    "depends": ["base", "account", "stock", "point_of_sale", "sale"],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_cron_data.xml",
        "views/res_config_settings_views.xml",
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": False,
}
