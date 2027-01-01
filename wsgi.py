from kayfabe_provider import create_app, sources

app = create_app()
sources.warm()

if __name__ == '__main__':
    import os
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 8084)))
