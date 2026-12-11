// Mesh import follows MuJoCo's plugin/sdf/sdflib.cc (Copyright 2022 DeepMind
// Technologies Limited, Apache License 2.0). SdfLib is MIT licensed.
// Native rigid mesh SDF with exact triangle-distance queries.
// Uses MuJoCo 3.3.1's pinned SdfLib dependency and its ExactOctreeSdf accelerator
// instead of interpolating an approximate cubic distance cache. Geometry remains
// in metres. Query accuracy does not depend on the octree's acceleration depth.
#include <mujoco/mujoco.h>
#include <SdfLib/ExactOctreeSdf.h>
#include <SdfLib/utils/Mesh.h>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <memory>
#include <stdexcept>
#include <sstream>
#include <vector>

namespace {
struct Cache {
  sdflib::BoundingBox box;
  std::unique_ptr<sdflib::ExactOctreeSdf> sdf;
  std::vector<glm::dvec4> planes;

  Cache(const mjModel* model, int instance) {
    int geom = -1;
    for (int i = 0; i < model->ngeom; ++i) {
      if (model->geom_plugin[i] != instance) continue;
      if (geom != -1) throw std::runtime_error("Use one mesh geom per SDF instance.");
      geom = i;
    }
    if (geom == -1 || model->geom_type[geom] != mjGEOM_SDF)
      throw std::runtime_error("The SDF instance needs one native mesh geom.");
    const int mesh = model->geom_dataid[geom];
    if (mesh < 0) throw std::runtime_error("The SDF geom needs a mesh asset.");
    const char* depth_option = mj_getPluginConfig(model, instance, "max_depth");
    const char* leaf_option = mj_getPluginConfig(model, instance, "triangles_per_leaf");
    const int depth = depth_option && *depth_option ? std::atoi(depth_option) : 6;
    const int triangles = leaf_option && *leaf_option ? std::atoi(leaf_option) : 32;
    if (depth < 4 || depth > 10 || triangles < 8 || triangles > 256)
      throw std::runtime_error("Choose an SDF depth of 4..10 and 8..256 triangles per leaf.");
    const int vertex_count = model->mesh_vertnum[mesh];
    const int face_count = model->mesh_facenum[mesh];
    std::vector<glm::vec3> vertices(vertex_count);
    std::vector<unsigned int> indices(3 * face_count);
    for (int i = 0; i < vertex_count; ++i) {
      const float* raw = model->mesh_vert + 3 * (model->mesh_vertadr[mesh] + i);
      mjtNum point[3] = {raw[0], raw[1], raw[2]};
#if mjVERSION_HEADER < 337
      // 3.3.1 maps SDF queries back into the original mesh frame. 3.3.7
      // queries in the compiler's centered/aligned geom frame instead.
      mju_rotVecQuat(point, point, model->mesh_quat + 4 * mesh);
      mju_addTo3(point, model->mesh_pos + 3 * mesh);
#endif
      vertices[i] = glm::vec3(point[0], point[1], point[2]);
    }
    for (int i = 0; i < 3 * face_count; ++i)
      indices[i] = model->mesh_face[3 * model->mesh_faceadr[mesh] + i];
    const char* convex_option = mj_getPluginConfig(model, instance, "convex");
    if (convex_option && std::strcmp(convex_option, "1") == 0) {
      // Furniture contacts already are convex hulls. Their maximum plane
      // function has exactly the same zero surface and a unit face gradient.
      // It is not the Euclidean corner distance, and is used only for the
      // measured pillow/furniture contact layer, never for concave pillows.
      const char* prepared = mj_getPluginConfig(model, instance, "planes");
      if (prepared && *prepared) {
        std::istringstream input(prepared);
        std::vector<double> values;
        double value;
        while (input >> value) {
          if (!std::isfinite(value) || values.size() >= 8192)
            throw std::runtime_error("Invalid prepared convex contact planes.");
          values.push_back(value);
        }
        if (!input.eof() || values.size() % 4 != 0 || values.size() < 16)
          throw std::runtime_error("Prepared convex contact planes need complete quadruples.");
        for (size_t i = 0; i < values.size(); i += 4) {
          mjtNum normal[3] = {values[i], values[i+1], values[i+2]};
          double offset = values[i+3];
#if mjVERSION_HEADER >= 337
          offset += mju_dot3(normal, model->mesh_pos + 3*mesh);
          mjtNum inverse[4];
          mju_negQuat(inverse, model->mesh_quat + 4*mesh);
          mju_rotVecQuat(normal, normal, inverse);
#endif
          const double length = mju_norm3(normal);
          if (length < 1e-12) throw std::runtime_error("A convex plane needs a finite normal.");
          glm::dvec4 plane(normal[0]/length,normal[1]/length,normal[2]/length,offset/length);
          for (const auto& vertex : vertices)
            if (glm::dot(glm::dvec3(plane), glm::dvec3(vertex)) + plane.w > 2e-6)
              throw std::runtime_error("Prepared planes must enclose their compiled source hull.");
          planes.push_back(plane);
        }
        return;
      }
      glm::dvec3 center(0);
      for (const auto& vertex : vertices) center += glm::dvec3(vertex);
      center /= vertices.size();
      for (int face = 0; face < face_count; ++face) {
        const glm::dvec3 a(vertices[indices[3*face]]);
        const glm::dvec3 b(vertices[indices[3*face+1]]);
        const glm::dvec3 c(vertices[indices[3*face+2]]);
        glm::dvec3 normal = glm::cross(b-a, c-a);
        const double length = glm::length(normal);
        if (length < 1e-14) throw std::runtime_error("A convex contact has a degenerate face.");
        normal /= length;
        if (glm::dot(normal, center-a) > 0) normal = -normal;
        const double offset = -glm::dot(normal, a);
        for (const auto& vertex : vertices)
          if (glm::dot(normal, glm::dvec3(vertex)) + offset > 2e-6)
            throw std::runtime_error("Only verified convex contact hulls can use plane surfaces.");
        bool duplicate = false;
        for (const auto& plane : planes)
          if (glm::length(glm::dvec3(plane)-normal) < 1e-6 && std::abs(plane.w-offset) < 1e-7)
            duplicate = true;
        if (!duplicate) planes.emplace_back(normal, offset);
      }
      if (planes.size() < 4 || planes.size() > 2048)
        throw std::runtime_error("The convex contact must enclose a bounded volume.");
      return;
    }
    if (convex_option && *convex_option && std::strcmp(convex_option, "0") != 0)
      throw std::runtime_error("Choose convex=0 or convex=1 explicitly.");
    sdflib::Mesh input(vertices.data(), vertex_count, indices.data(), indices.size());
    input.computeBoundingBox();
    box = input.getBoundingBox();
    const glm::vec3 size = box.getSize();
    box.addMargin(.1f * std::max({size.x, size.y, size.z}));
    sdf = std::make_unique<sdflib::ExactOctreeSdf>(input, box, depth, 3, triangles, 1);
    box = sdf->getGridBoundingBox();
  }

  mjtNum Distance(const mjtNum point[3]) const {
    if (!planes.empty()) {
      double distance = -INFINITY;
      for (const auto& plane : planes)
        distance = std::max(distance, plane.x*point[0]+plane.y*point[1]+plane.z*point[2]+plane.w);
      return distance;
    }
    glm::vec3 sample(point[0], point[1], point[2]);
    const glm::vec3 center = box.getCenter();
    const glm::vec3 half = .5f * box.getSize();
    const glm::vec3 clamped = glm::clamp(sample, center - half + 1e-6f, center + half - 1e-6f);
    return sdf->getDistance(clamped) + glm::length(sample - clamped);
  }

  void Gradient(mjtNum gradient[3], const mjtNum point[3]) const {
    if (!planes.empty()) {
      const glm::dvec4* closest = &planes.front();
      double distance = -INFINITY;
      for (const auto& plane : planes) {
        const double value = plane.x*point[0]+plane.y*point[1]+plane.z*point[2]+plane.w;
        if (value > distance) { distance = value; closest = &plane; }
      }
      for (int axis = 0; axis < 3; ++axis) gradient[axis] = (*closest)[axis];
      return;
    }
    glm::vec3 sample(point[0], point[1], point[2]);
    const glm::vec3 offset = glm::abs(sample - box.getCenter()) - .5f * box.getSize();
    if (std::max({offset.x, offset.y, offset.z}) < -1e-6f) {
      glm::vec3 value;
      sdf->getDistance(sample, value);
      for (int i = 0; i < 3; ++i) gradient[i] = value[i];
    } else {
      const mjtNum epsilon = 1e-5;
      for (int axis = 0; axis < 3; ++axis) {
        mjtNum low[3] = {point[0], point[1], point[2]};
        mjtNum high[3] = {point[0], point[1], point[2]};
        low[axis] -= epsilon;
        high[axis] += epsilon;
        gradient[axis] = (Distance(high) - Distance(low)) / (2 * epsilon);
      }
    }
  }
};

const Cache* cache(const mjData* data, int instance) {
  return reinterpret_cast<const Cache*>(data->plugin_data[instance]);
}
}  // namespace

extern "C" int roboscenario_register_mesh_sdf() {
  if (mj_version() != mjVERSION_HEADER) return -1;
  mjpPlugin plugin;
  mjp_defaultPlugin(&plugin);
  plugin.name = "roboscenario.sdf.mesh";
  plugin.capabilityflags = mjPLUGIN_SDF;
  static const char* attributes[] = {"max_depth", "triangles_per_leaf", "aabb", "convex", "planes"};
  plugin.nattribute = 5;
  plugin.attributes = attributes;
  plugin.nstate = [](const mjModel*, int) { return 0; };
  plugin.init = [](const mjModel* model, mjData* data, int instance) {
    try {
      data->plugin_data[instance] = reinterpret_cast<uintptr_t>(new Cache(model, instance));
      return 0;
    } catch (const std::exception& error) {
      mju_warning("Mesh SDF initialization failed: %s", error.what());
      return -1;
    }
  };
  plugin.destroy = [](mjData* data, int instance) { delete cache(data, instance); };
  // Caches are immutable; mjData's already initialized cache needs no state copy.
  plugin.copy = [](mjData*, const mjModel*, const mjData*, int) {};
  plugin.reset = [](const mjModel*, mjtNum*, void*, int) {};
  plugin.compute = [](const mjModel*, mjData*, int, int) {};
  plugin.sdf_distance = [](const mjtNum point[3], const mjData* data, int instance) {
    return cache(data, instance)->Distance(point);
  };
  plugin.sdf_gradient = [](mjtNum gradient[3], const mjtNum point[3], const mjData* data, int instance) {
    cache(data, instance)->Gradient(gradient, point);
  };
  return mjp_registerPlugin(&plugin);
}

// Read-only diagnostic batch: points use the original mesh's body-local frame.
extern "C" int roboscenario_mesh_sdf_distances(const mjModel* model, const mjData* data,
                                              int geom, int count, const double* points,
                                              double* distances) {
  if (mj_version() != mjVERSION_HEADER || geom < 0 || geom >= model->ngeom || count < 0)
    return 0;
  const int instance = model->geom_plugin[geom];
  if (instance < 0 || !data->plugin_data[instance]) return 0;
  const mjpPlugin* plugin = mjp_getPluginAtSlot(model->plugin[instance]);
  if (!plugin || std::strcmp(plugin->name, "roboscenario.sdf.mesh") != 0) return 0;
  for (int i = 0; i < count; ++i) {
    for (int axis = 0; axis < 3; ++axis)
      if (!std::isfinite(points[3*i + axis])) return 0;
    mjtNum point[3] = {points[3*i], points[3*i+1], points[3*i+2]};
#if mjVERSION_HEADER >= 337
    const int mesh = model->geom_dataid[geom];
    mjtNum inverse[4];
    mju_subFrom3(point, model->mesh_pos + 3 * mesh);
    mju_negQuat(inverse, model->mesh_quat + 4 * mesh);
    mju_rotVecQuat(point, point, inverse);
#endif
    distances[i] = cache(data, instance)->Distance(point);
  }
  return 1;
}
