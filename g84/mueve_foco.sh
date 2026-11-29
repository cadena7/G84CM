#!/bin/bash

# afranco - grulla lab setup
cd /home/observa/cadena/guiador/g84

source fns_g84.sh

ejefoco RST_S ERROR_MAXX 0

ejefoco DAX -5000

sleep 6

ejefoco DAX 0
