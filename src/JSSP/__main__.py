import sys

from ._cli import main

# the worker processes of tabu search import this file again
if __name__ == '__main__':
    sys.exit(main())
