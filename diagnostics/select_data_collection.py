Import("env")
env.Replace(PROJECT_SRC_DIR=env.subst("$PROJECT_DIR/diagnostics/data_collection"))
