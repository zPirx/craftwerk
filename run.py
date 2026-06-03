import sys
from pathlib import Path

# Add src/ to the path
sys.path.insert(0, str(Path(__file__).parent / "src"))

# Run the proper main function
from dev_center.main import main

if __name__ == '__main__':
    main()
