import pgserver, tempfile, pathlib
d = pathlib.Path("pruebas/_pg")
srv = pgserver.get_server(str(d), cleanup_mode=None)
print(srv.psql("select version();"))
print(srv.psql("create extension if not exists vector; select extversion from pg_extension where extname='vector';"))
print(srv.get_uri())
