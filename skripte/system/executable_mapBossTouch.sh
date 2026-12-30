#!/bin/bash


mapfile -t displays < <(xrandr | grep connected | grep -v disconnected | awk '{print $1}')

echo "Displays"
i=0
selections=()
for disp in "${displays[@]}"; do
  ((i+=1))
  echo "  (${i}) ${disp}"
  selections[i]=${disp}
done

echo "Select display"
read -r selected

selected_disp=${selections[selected]}
# echo "Changing to ${selected}"
echo "Changing to ${selected_disp}"


mapfile -t touchscreens < <(xinput --list | grep -i 'Touch Digitizer' | sed -n 's/.*id=\([0-9]\+\).*/\1/p')

# echo ${wacoms}

for id in "${touchscreens[@]}"; do
  [ -n "$id" ] || continue
  echo "Setting id=${id} to Display ${selected_disp}"
  xinput map-to-output "${id}" "${selected_disp}"
done
