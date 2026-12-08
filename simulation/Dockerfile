ARG ROS_BASE=ros:lyrical-ros-base-resolute
FROM ${ROS_BASE} AS ros
RUN apt-get update \
    && apt-get install -y --no-install-recommends ros-lyrical-demo-nodes-cpp \
    && rm -rf /var/lib/apt/lists/*

FROM ros AS gazebo
RUN apt-get update \
    && apt-get install -y --no-install-recommends ros-lyrical-ros-gz \
    && rm -rf /var/lib/apt/lists/*
